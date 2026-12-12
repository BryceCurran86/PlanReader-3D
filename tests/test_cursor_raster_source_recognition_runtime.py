"""CU01–CU30 raster recognition: fail-closed, no invented geometry, no FIRM."""
from __future__ import annotations

import hashlib
import inspect
import math

import cv2
import fitz
import numpy as np

from pb_cursor_raster_source_recognition_runtime import (
    TASK_IDS,
    attach_cursor_raster_evidence_to_canonical_trace,
    authenticate_raster_vector_registration,
    bbox_hits_cursor_schedule_or_legend_code_negative,
    compile_cursor_raster_recognition,
    corroborate_max_inside_face_on_receipt,
    cursor_decoded_page_is_foreign_to_plan_finish_scope,
    cursor_decoded_pages_for_plan_finish_scope,
    cursor_decoded_pages_for_plan_finish_scope_from_fitz,
    cursor_document_schedule_or_legend_code_typed_negatives,
    cursor_exclude_packed_legend_material_candidates,
    cursor_exclude_schedule_or_legend_code_occurrences,
    cursor_recovered_schedule_block_untrusted_is_typography_only,
    cursor_admit_recovered_schedule_block,
    cursor_schedule_untrusted_token_is_typography_only,
    cursor_filter_material_occurrence_results,
    cursor_foreign_decoded_page_ids,
    cursor_native_words_from_fitz_page,
    cursor_page_role_from_title_or_native_text,
    cursor_page_role_receipt,
    cursor_page_roles_from_fitz_document,
    cursor_page_roles_from_native_words,
    cursor_plan_sheet_material_code_occurrences,
    cursor_same_native_block_room_label_and_code_pairs,
    cursor_extract_plan_sheet_finish_marks,
    cursor_plan_sheet_finish_code_counts,
    cursor_merge_plan_sheet_finish_marks,
    cursor_open_plan_section_label_receipts,
    cursor_finish_marks_inside_box,
    cursor_section_vs_parent_room_receipt,
    cursor_false_internal_wall_assumption_faces,
    cursor_hatch_regions_inside_parent_box,
    cursor_extract_plan_sheet_hatch_tick_regions,
    cursor_white_background_fill_receipts,
    cursor_white_fill_is_not_wall_or_room,
    cursor_hatch_ticks_inside_parent_polygon,
    cursor_section_registration_handoff,
    cursor_section_registration_is_not_scale_or_bind,
    cursor_max_inside_face_is_not_section_or_bind,
    cursor_wall_band_faces_are_not_wall_authority,
    cursor_wall_vs_annotation_is_not_thickness_authority,
    cursor_short_returns_are_not_walls,
    cursor_interrupted_faces_are_not_connectors,
    cursor_genuine_wall_gaps_are_not_bind_or_openings,
    cursor_raster_budget_is_not_unique_bind,
    cursor_protected_quantities_are_retained,
    cursor_raster_handoff_is_not_a_merge,
    cursor_raster_colour_is_not_finish_authority,
    cursor_source_snap_is_not_a_join,
    cursor_non_wall_enclosed_loops_are_not_walls,
    cursor_one_hop_connectivity_is_not_wall_authority,
    cursor_evidence_ranking_is_not_wall_authority,
    cursor_opening_host_candidates_are_ambiguous,
    cursor_assumed_or_empty_detector_is_not_firm,
    cursor_title_block_scale_is_not_page_scale,
    cursor_competing_scale_resolver_is_not_authority,
    cursor_hosted_opening_geometry_is_diagnostic,
    cursor_canonical_translation_is_not_takeoff,
    cursor_gold_or_expected_is_not_authority,
    cursor_tie_break_is_not_authority,
    cursor_wall_candidate_status_is_not_existence,
    cursor_filename_or_project_name_is_not_prediction,
    cursor_detection_is_not_measurement_authority,
    cursor_ai_output_is_not_firm,
    cursor_unknown_or_ambiguous_must_abstain,
    cursor_room_face_candidates_are_not_walls,
    cursor_new_topology_stays_in_shadow,
    cursor_second_vocabulary_is_not_authority,
    cursor_retain_all_plausible_candidates,
    cursor_second_quantity_schema_is_not_authority,
    cursor_existing_evidence_contracts_are_required,
    cursor_second_canonical_graph_is_not_authority,
    cursor_source_identity_ownership_is_required,
    cursor_authenticated_opening_is_not_full_height_void,
    cursor_primitive_provenance_must_be_retained,
    cursor_endpoint_only_id_is_not_wall_identity,
    cursor_typed_negatives_do_not_delete_candidates,
    cursor_proximity_or_envelope_bind_is_not_host,
    cursor_typical_or_default_is_not_scale_or_height,
    cursor_gap_arc_or_tag_does_not_fabricate_opening,
    cursor_threshold_tuning_is_not_authority,
    cursor_commercial_rows_stay_unpublished,
    cursor_live_predictions_stay_unchanged,
    cursor_furniture_loops_are_not_walls,
    cursor_extract_from_pdf_is_not_raster_authority,
    cursor_table_roles_are_not_walls,
    cursor_grid_roles_are_not_walls,
    cursor_glazing_roles_are_not_walls,
    cursor_geometric_gap_width_is_not_authority,
    cursor_dimension_roles_are_not_walls,
    cursor_hatch_ticks_are_not_authority,
    cursor_count_or_area_default_is_not_authority,
    cursor_one_number_callout_is_not_two_axis,
    cursor_user_approved_assumed_height_is_not_firm,
    cursor_signed_output_bytes_stay_identical,
    cursor_production_and_benchmark_stay_separated,
    cursor_unnamed_default_height_is_not_firm,
    cursor_scorer_tolerance_is_not_authority,
    cursor_development_score_is_not_authority,
    cursor_benchmark_mapping_is_not_prediction,
    cursor_shared_source_segments_are_not_two_walls,
    cursor_length_is_not_a_discard_reason,
    cursor_owned_height_evidence_is_required,
    cursor_one_sided_adjacency_is_not_host,
    cursor_orientation_conflict_is_not_hosted_span,
    cursor_missing_jamb_is_not_hosted_span,
    cursor_invalid_centerline_is_not_length,
    cursor_identity_mismatch_is_not_length,
    cursor_measurement_input_abstain_is_not_length,
    cursor_physical_existence_atom_is_required,
    cursor_tiny_or_untraceable_loop_is_not_room,
    cursor_unsafe_viewport_is_not_topology,
    cursor_junction_review_is_not_chain,
    cursor_dashed_or_layer_metadata_is_not_discard,
    cursor_scale_binding_requires_firm_measurement,
    cursor_unpaired_dangling_end_is_not_host,
    cursor_stale_or_conflicting_must_abstain,
    cursor_typical_door_width_is_not_scale,
    cursor_generic_figured_dimension_is_not_firm,
    cursor_l_corner_or_endpoint_is_not_chain,
    cursor_two_wall_host_is_ambiguous,
    cursor_graphic_scale_bar_is_not_page_scale,
    cursor_cid_decoded_label_is_not_firm,
    cursor_derived_viewport_is_not_firm,
    cursor_non_representative_wall_must_not_publish,
    cursor_entity_status_disagreement_is_rejected,
    cursor_shadow_graph_is_not_firm,
    cursor_rejected_crossing_is_not_chain,
    cursor_unresolved_junction_is_not_chain,
    cursor_default_ceiling_height_is_not_firm,
    cursor_jobhub_blocked_row_is_refused,
    cursor_text_frame_is_not_a_discard,
    cursor_cross_project_authority_is_rejected,
    cursor_stale_signed_receipt_is_not_authority,
    cursor_silent_identity_conflict_must_abstain,
    cursor_partial_opening_universe_is_not_count,
    cursor_commit_receipt_bypass_is_rejected,
    cursor_duplicated_nested_json_must_abstain,
    cursor_hosted_opening_wall_binding_is_diagnostic,
    cursor_ranking_corroborated_is_not_host,
    cursor_default_two_point_eight_is_not_firm,
    cursor_w10_takeoff_eligible_stays_false,
    cursor_unproven_opening_kind_is_not_firm,
    cursor_unpublished_source_room_face_is_not_finish,
    cursor_missing_host_is_not_opening,
    cursor_unproven_frame_is_not_opening,
    cursor_elevation_frame_area_is_not_firm,
    cursor_diagnostic_substage_is_not_score,
    cursor_unpublished_room_outline_is_not_finish,
    cursor_assumed_external_door_height_is_not_firm,
    cursor_candidate_topology_is_not_firm,
    cursor_unpublished_finish_definition_is_not_occurrence,
    cursor_incomplete_schedule_is_not_count,
    cursor_undocumented_raked_pitch_is_not_firm,
    cursor_ceiling_plan_without_independent_frame_is_not_firm,
    cursor_fill_without_void_is_not_opening,
    cursor_schedule_type_is_not_opening,
    cursor_competing_cross_sheet_registration_is_not_firm,
    cursor_unordered_width_height_is_not_two_axis,
    cursor_plain_floor_area_is_not_finish,
    cursor_w5_floor_area_is_not_quantity,
    cursor_figured_area_is_not_opening,
    cursor_w10_deduction_authority_stays_false,
    cursor_w9_does_not_mutate_topology,
    cursor_w4_length_is_not_quantity,
    cursor_w4_thickness_is_not_authority,
    cursor_finish_under_wall_is_not_finish,
    cursor_w10_height_is_not_quantity,
    cursor_w10_openings_are_not_universe,
    cursor_multiple_snapshots_are_never_aliased,
    cursor_w7_host_is_not_opening,
    cursor_duplicate_wall_ids_must_abstain,
    cursor_overlapping_source_segments_must_abstain,
    cursor_bare_viewport_or_level_is_not_distinct,
    cursor_physical_identities_are_required,
    cursor_legacy_default_is_not_firm,
    cursor_scale_binding_universe_must_be_complete,
    cursor_default_collector_keeps_behavior,
    cursor_historical_bodies_are_retained,
    cursor_published_count_is_not_new_recovery,
    cursor_append_only_area_is_not_new_count,
    cursor_non_floor_plan_page_is_not_recovery,
    cursor_published_net_wall_is_not_new_recovery,
    cursor_shadow_hosted_span_is_not_firm,
    cursor_unsupported_opening_area_is_not_recovery,
    cursor_hosted_opening_evidence_found_is_not_firm,
    cursor_hosted_opening_evidence_abstained_is_not_firm,
    cursor_opening_provenance_shadow_is_not_firm,
    cursor_opening_deduction_readiness_is_not_firm,
    cursor_unwired_wall_net_area_is_not_firm,
    cursor_schedule_tag_deduction_is_not_hosted_span,
    cursor_w7_hatch_span_unreconciled_is_not_firm,
    cursor_width_without_scale_is_not_firm,
    cursor_fill_hits_zero_is_not_wall,
    cursor_new_shadow_opening_count_is_not_firm,
    cursor_candidate_multi_is_not_two_walls,
    cursor_pt_band_pairs_are_not_thickness,
    cursor_gold_free_shadow_runner_is_not_firm,
    cursor_canonical_wall_openings_stay_empty,
    cursor_canonical_opening_takeoff_stays_false,
    cursor_gold_join_evaluator_is_not_firm,
    cursor_unsealed_shadow_bundle_is_not_gold_join,
    cursor_abstained_quantity_drops_commercial_row,
    cursor_compare_shadow_quantities_is_not_gold,
    cursor_migration_extract_pipeline_is_not_firm,
    cursor_opening_count_migration_gate_stays_new_shadow,
    cursor_later_boundary_does_not_promote,
    cursor_unreviewed_ai_row_is_not_estimator_review,
    cursor_frozen_provider_output_is_not_firm,
    cursor_eligibility_decision_is_not_gold,
    cursor_extract_after_seal_is_rejected,
    cursor_legacy_envelope_is_not_wall_identity,
    cursor_room_face_takeoff_is_not_second_graph,
    cursor_analyse_pdf_page_is_not_scale,
    cursor_ghosts_are_not_deleted,
    cursor_page_units_have_no_identity,
    cursor_provisional_is_never_corroborated,
    cursor_dropped_graphic_state_is_not_reconstructed,
    cursor_ambiguous_room_label_binds_none,
    cursor_two_texts_in_one_room_must_abstain,
    cursor_w10_review_state_is_never_confirmed,
    cursor_three_room_wall_is_not_adjacency,
    cursor_diagnostic_harness_is_not_wall_truth,
    cursor_entity_evidence_requires_matching_id,
    cursor_w2_has_no_metres_or_thickness,
    cursor_empty_or_nonfinite_id_is_rejected,
    cursor_quantity_evidence_requires_stable_contract_id,
    cursor_viewport_bbox_is_never_inferred,
    cursor_allow_derived_is_off_by_default,
    cursor_w9_does_not_decide_wall_truth,
    cursor_w4_double_line_pairing_is_not_attempted,
    cursor_unused_room_label_stays_unbound,
    cursor_fill_hatch_evidence_is_unavailable,
    cursor_w5_label_stays_empty,
    cursor_diagnostic_payload_omits_machine_identity,
    cursor_w4_metres_stay_null_until_owned,
    cursor_w4_representation_is_single_line,
    cursor_w4_interior_exterior_stays_unresolved,
    cursor_w7_hosted_status_is_not_reachable,
    cursor_w5_duplicate_polygons_are_collapsed_not_deleted,
    cursor_w4_merge_only_through_continues_as,
    cursor_w6_interior_exterior_from_room_count,
    cursor_w4_status_stays_candidate,
    cursor_w5_area_is_page_pts2_only,
    cursor_diagnostic_json_is_canonical_contract,
    cursor_w8_does_not_reuse_attach_room_labels,
    cursor_w4_non_simple_chain_uses_fallback_ordering,
    cursor_w5_unbounded_exterior_is_excluded,
    cursor_w4_chain_extension_blocked_is_recorded,
    cursor_w10_ids_are_reused_verbatim,
    cursor_w4_thickness_authority_stays_provisional,
    cursor_w10_does_not_publish_floor_area,
    cursor_w10_wall_height_stays_unmeasured,
    cursor_w10_room_height_stays_unmeasured,
    cursor_w10_unresolved_endpoints_stay_unmeasured,
    cursor_w10_never_emits_canonical_opening,
    cursor_w10_does_not_compose_a_building,
    cursor_w10_level_elevation_stays_unmeasured,
    cursor_w10_room_number_stays_unpublished,
    cursor_w10_does_not_emit_quantity_evidence,
    cursor_w10_level_index_is_not_storey_identity,
    cursor_w10_never_emits_canonical_floor,
    cursor_w10_never_emits_canonical_ceiling,
    cursor_w10_never_emits_canonical_roof,
    cursor_w10_never_emits_finish_surfaces,
    cursor_w10_space_name_is_not_exclusive_room,
    cursor_w10_never_emits_canonical_soffit,
    cursor_w10_never_emits_canonical_column,
    cursor_w10_does_not_wire_live_extraction,
    cursor_w10_never_emits_canonical_balcony,
    cursor_w10_never_emits_canonical_parapet,
    cursor_w10_does_not_redecide_interior_exterior,
    cursor_w10_never_emits_canonical_balustrade,
    cursor_w10_never_emits_canonical_screen,
    cursor_w10_does_not_resolve_ambiguous_host,
    cursor_w10_level_review_stays_required,
    cursor_w10_opening_host_ids_are_informational,
    cursor_w10_does_not_redecide_w8,
    cursor_section_label_is_not_exclusive_room,
    cursor_parent_box_from_open_plan_section_labels,
    cursor_plan_sheet_finish_marks_for_registrar,
    cursor_open_plan_section_finish_handoff,
    cursor_competing_same_code_plan_marks,
    cursor_unique_floor_mark_bind_for_claimed_xy,
    cursor_skip_unique_floor_mark_registrar_for_support_box,
    cursor_open_plan_section_cross_view_bind,
    cursor_tgt_in_floor_is_not_exclusive_room,
    cursor_parent_floor_covered_by_support_box,
    cursor_extra_codes_from_schedule_definitions,
    cursor_extra_codes_from_source,
    cursor_extra_codes_from_claim,
    cursor_stamp_source_extra_codes,
    cursor_extra_codes_for_finish_scope_packet,
    cursor_register_cross_sheet_floor_finish_with_section_handoffs,
    cursor_hatch_cannot_issue_section_quantity,
    cursor_skip_rcp_unique_bind_for_open_plan_section,
    cursor_union_caller_extra_codes,
    cursor_target_box_is_not_room_polygon,
    cursor_section_not_room_bind_gate,
    cursor_mm_tokens_are_not_scale_or_section_box,
    cursor_copy_review_dimension_tokens_onto_section_row,
    cursor_false_internal_wall_faces_are_not_walls,
    cursor_section_transition_gaps_are_not_walls,
    cursor_label_parent_box_is_not_room_or_wall,
    cursor_same_block_label_code_pairs_are_not_unique_bind,
    cursor_annotation_thin_runs_are_not_walls,
    cursor_overlapping_raster_tiles_are_not_merged_walls,
    cursor_native_vector_overlay_wins_over_raster,
    cursor_raster_vector_registration_is_not_scale_or_bind,
    cursor_internal_raster_segments_are_not_walls,
    cursor_raster_t_junctions_are_not_walls,
    cursor_raster_corner_junctions_are_not_walls,
    cursor_raster_thickness_steps_are_not_wall_authority,
    cursor_double_line_drafting_is_not_wall_authority,
    cursor_isolated_raster_piers_are_not_walls,
    cursor_angled_raster_boundaries_are_not_walls,
    cursor_competing_raster_perimeters_are_not_a_selection,
    cursor_raster_coverage_discontinuities_are_not_walls,
    cursor_unresolved_raster_segment_receipts_are_not_walls,
    cursor_raster_doorway_interruptions_are_topology_only,
    cursor_raster_window_frames_are_not_walls,
    cursor_raster_door_leaves_are_not_walls,
    cursor_raster_slider_tracks_are_not_walls,
    cursor_raster_damaged_ink_is_not_an_opening,
    cursor_shared_pier_adjacent_openings_are_not_merged,
    cursor_raster_doorway_closures_are_topology_only,
    cursor_raster_room_perimeter_gaps_are_not_walls,
    cursor_raster_styles_are_retained_not_merged,
    cursor_corroborated_figured_area_section_handoff,
    cursor_open_plan_section_quantity_from_finish_result,
    cursor_open_plan_section_quantity_from_handoffs,
    cursor_open_plan_section_quantity_from_floors,
    cursor_open_plan_section_quantity_from_claim,
    cursor_open_plan_section_consume_from_claim,
    cursor_recover_authenticated_parent_bounding_walls,
    cursor_apply_authenticated_parent_bounding_walls_to_claim,
    cursor_issue_authenticated_section_through_commercial_exporter,
    cursor_open_plan_section_handoffs_from_carrier,
    cursor_open_plan_section_recoveries_from_floors,
    cursor_attach_cu30_canonical_handoff,
    cursor_attach_open_plan_section_handoffs,
    cursor_attach_open_plan_section_recoveries,
    cursor_cu30_canonical_handoff_from_carrier,
    cursor_cu30_mm_tokens_from_carrier,
    cursor_merge_open_plan_section_handoffs,
    cursor_open_plan_section_quantity_from_carriers,
    cursor_open_plan_section_names_inside_parent,
    cursor_open_plan_section_boundary_receipt,
    cursor_title_strip_room_name_receipts,
    cursor_plan_sheet_room_label_receipts,
    cursor_same_native_block_dimension_tokens,
    cursor_plan_sheet_mm_dimension_tokens,
    cursor_open_plan_section_identities_inside_box,
    stamp_cursor_extractor_finish_scope_live,
    cursor_finish_scope_packet_from_extractor,
    cursor_finish_scope_packet_from_pdf_bytes,
    cursor_finish_scope_packet_from_source,
    cursor_raster_handoff_live_status,
    cursor_schedule_or_legend_code_typed_negatives,
    max_inside_face_from_canonical_trace,
    max_raster_axis_segments_from_canonical_trace,
    native_vector_segments_from_page_drawings,
    registration_scale_from_authenticated_matrix,
    run_cursor_raster_recognition_stage,
)
from pb_raster_opening_source_primitives import (
    RASTER_LINE_RUN,
    RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION,
    RASTER_OPENING_PRIMITIVE_SCHEMA_VERSION,
    RASTER_THIN_INK_RUN,
    RASTER_WALL_BAND_END,
    RASTER_WALL_BAND_FACE,
    RasterOpeningSourcePrimitive,
)


def _prim(kind: str, geom: tuple[float, float, float, float]) -> RasterOpeningSourcePrimitive:
    return RasterOpeningSourcePrimitive(
        primitive_kind=kind,
        pixel_geometry=geom,
        geometry_pt=geom,
    )


def _box_faces() -> tuple[RasterOpeningSourcePrimitive, ...]:
    # Unique outer rectangle of paired wall-band faces (double-line).
    return (
        _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 110.0, 10.0)),
        _prim(RASTER_WALL_BAND_FACE, (10.0, 18.0, 110.0, 18.0)),
        _prim(RASTER_WALL_BAND_FACE, (10.0, 110.0, 110.0, 110.0)),
        _prim(RASTER_WALL_BAND_FACE, (10.0, 118.0, 110.0, 118.0)),
        _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 10.0, 118.0)),
        _prim(RASTER_WALL_BAND_FACE, (18.0, 10.0, 18.0, 118.0)),
        _prim(RASTER_WALL_BAND_FACE, (110.0, 10.0, 110.0, 118.0)),
        _prim(RASTER_WALL_BAND_FACE, (118.0, 10.0, 118.0, 118.0)),
    )


def test_registration_requires_authenticated_sha_and_dpi():
    bad = authenticate_raster_vector_registration(
        dpi=144, source_image_sha256="not-a-hash",
    )
    assert bad.status == "ABSTAINED"
    skew = authenticate_raster_vector_registration(
        dpi=144,
        source_image_sha256="a" * 64,
        matrix_abcd=(1.0, 0.5, 0.0, 1.0),
    )
    assert skew.task_id == "CU10"
    assert skew.status == "ABSTAINED"
    ok = authenticate_raster_vector_registration(
        dpi=144, source_image_sha256="b" * 64, matrix_abcd=(2.0, 0.0, 0.0, 2.0),
    )
    assert ok.status == "CANDIDATE"
    assert ok.measurement_authorized is False


def test_thickness_vs_annotation_and_no_invented_connectors():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    thin = _prim(RASTER_THIN_INK_RUN, (200.0, 5.0, 220.0, 5.0))
    line = _prim(RASTER_LINE_RUN, (40.0, 20.0, 56.0, 20.0))
    receipt = compile_cursor_raster_recognition(
        (left, right, partner, thin, line),
        source_sha256="c" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="c" * 64,
        ),
    )
    assert receipt["invented_geometry"] is False
    assert receipt["measurement_authorized"] is False
    assert receipt["commercial_publishable"] is False
    assert receipt["official_frozen120_score_change"] == 0
    section = receipt["max_canonical_handoff"]["open_plan_section_evidence"]
    assert section["implies_partition_wall"] is False
    assert section["splits_parent_room"] is False
    assert section["section_polygon_invented"] is False
    assert section["use_section_label_as_floor_polygon_target"] is False
    assert section["section_label_is_not_exclusive_room"] is True
    assert section["unique_floor_mark_bind_allowed"] is False
    assert section["tgt_in_floor_unique_bind_forbidden"] is True
    assert section["target_box_used_as_room_polygon"] is False
    assert section["use_floor_in_tgt_only"] is True
    assert section["min_parent_cover"] == 0.95
    assert section["min_box_cover"] == 0.15
    assert section["skip_half_cover_unique_bind"] is True
    assert section["section_boundary_ambiguous"] is True
    assert section["independent_section_quantity_allowed"] is False
    assert section["use_figured_box_as_room_polygon"] is False
    assert section["use_corroborated_figured_area_as_section"] is False
    assert section["drop_occurrence_after_skip"] is False
    assert "plan_sheet_mm_dimension_tokens" in section
    assert section["title_strip_room_names"] == []
    assert section["label_rows"] == []
    assert section["mutates_canonical_walls_openings_rooms"] is False
    assert section["registration_status"] == "CANDIDATE"
    tasks = receipt["tasks"]
    assert set(tasks) <= set(TASK_IDS)
    assert tasks["CU03"]["status"] == "CANDIDATE"
    assert tasks["CU05"]["status"] == "CANDIDATE"
    assert tasks["CU05"]["invented_geometry"] is False
    assert tasks["CU21"]["status"] == "CANDIDATE"
    assert tasks["CU27"]["status"] == "CANDIDATE"
    # Gap is reported, not a new wall face.
    gap = tuple(tasks["CU05"]["geometries_pdf_pts"][0])
    assert gap[0] == 40.0 and gap[2] == 56.0
    assert tasks["CU19"]["status"] == "CANDIDATE"
    assert tasks["CU19"]["geometries_pdf_pts"]


def test_vector_openings_preserved_over_raster_and_competing_perimeters_abstain():
    outer = _box_faces()
    inner = (
        _prim(RASTER_WALL_BAND_FACE, (40.0, 40.0, 80.0, 40.0)),
        _prim(RASTER_WALL_BAND_FACE, (40.0, 48.0, 80.0, 48.0)),
        _prim(RASTER_WALL_BAND_FACE, (40.0, 80.0, 80.0, 80.0)),
        _prim(RASTER_WALL_BAND_FACE, (40.0, 88.0, 80.0, 88.0)),
        _prim(RASTER_WALL_BAND_FACE, (40.0, 40.0, 40.0, 88.0)),
        _prim(RASTER_WALL_BAND_FACE, (48.0, 40.0, 48.0, 88.0)),
        _prim(RASTER_WALL_BAND_FACE, (80.0, 40.0, 80.0, 88.0)),
        _prim(RASTER_WALL_BAND_FACE, (88.0, 40.0, 88.0, 88.0)),
    )
    receipt = compile_cursor_raster_recognition(
        outer + inner,
        source_sha256="d" * 64,
        page_index=1,
        native_vector_openings=(
            {"trace_opening_id": "o1", "bounds_pdf_pts": (38.0, 16.0, 58.0, 24.0)},
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="d" * 64,
        ),
    )
    assert receipt["tasks"]["CU18"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU18"]["competing_candidate_count"] >= 2
    assert receipt["tasks"]["CU01"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU01"]["reason"] == (
        "perimeter_selection_owned_by_max_no_candidate_supplied"
    )
    assert receipt["tasks"]["CU08"]["commercial_publishable"] is False


def test_cu31_authenticates_entire_exterior_perimeter_from_original_structural_geometry():
    outer = (
        (10.0, 10.0, 110.0, 10.0),
        (110.0, 10.0, 110.0, 110.0),
        (10.0, 110.0, 110.0, 110.0),
        (10.0, 10.0, 10.0, 110.0),
    )
    receipt = compile_cursor_raster_recognition(
        (),
        source_sha256="e" * 64,
        page_index=0,
        native_vector_segments=outer,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    cu31 = receipt["tasks"]["CU31"]
    assert cu31["status"] == "CANDIDATE"
    assert cu31["reason"] == (
        "original_structural_exterior_perimeter_authenticated_not_firm"
    )
    assert cu31["invented_geometry"] is False
    assert cu31["measurement_authorized"] is False
    assert cu31["commercial_publishable"] is False
    assert receipt["tasks"]["CU32"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU80"]["measurement_authorized"] is False
    assert receipt["tasks"]["CU80"]["commercial_publishable"] is False
    assert set(TASK_IDS) >= set(receipt["tasks"])
    assert all(tid in receipt["tasks"] for tid in TASK_IDS if int(tid[2:]) >= 31)
    consume_params = inspect.signature(
        cursor_open_plan_section_consume_from_claim
    ).parameters
    assert tuple(consume_params) == (
        "claim",
        "canonical_floor_id",
        "proposed_room_label",
        "corroborated_figured_area_m2",
    )

    missing_side = compile_cursor_raster_recognition(
        (),
        source_sha256="e" * 64,
        page_index=0,
        native_vector_segments=outer[:3],
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert missing_side["tasks"]["CU31"]["status"] == "ABSTAINED"
    assert missing_side["tasks"]["CU31"]["measurement_authorized"] is False

    gapped = compile_cursor_raster_recognition(
        (),
        source_sha256="e" * 64,
        page_index=0,
        native_vector_segments=(
            (10.0, 10.0, 90.0, 10.0),
            (110.0, 30.0, 110.0, 110.0),
            (10.0, 110.0, 110.0, 110.0),
            (10.0, 10.0, 10.0, 110.0),
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert gapped["tasks"]["CU31"]["status"] == "ABSTAINED"
    assert "no_invented_closure" in gapped["tasks"]["CU31"]["reason"]

    competing = compile_cursor_raster_recognition(
        (),
        source_sha256="e" * 64,
        page_index=0,
        native_vector_segments=outer + (
            (40.0, 40.0, 80.0, 40.0),
            (80.0, 40.0, 80.0, 80.0),
            (40.0, 80.0, 80.0, 80.0),
            (40.0, 40.0, 40.0, 80.0),
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert competing["tasks"]["CU31"]["status"] == "ABSTAINED"
    assert competing["tasks"]["CU31"]["competing_candidate_count"] >= 2

    raster_only = compile_cursor_raster_recognition(
        _box_faces(),
        source_sha256="e" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert raster_only["tasks"]["CU31"]["status"] == "ABSTAINED"
    assert raster_only["tasks"]["CU31"]["reason"] == (
        "no_original_structural_geometry_for_entire_exterior_perimeter"
    )


def test_cu32_cu35_recover_internals_junctions_shorts_and_piers():
    outer = (
        (10.0, 10.0, 110.0, 10.0),
        (110.0, 10.0, 110.0, 110.0),
        (10.0, 110.0, 110.0, 110.0),
        (10.0, 10.0, 10.0, 110.0),
    )
    closed = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=outer,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert closed["tasks"]["CU32"]["status"] == "ABSTAINED"
    assert closed["tasks"]["CU33"]["status"] == "CANDIDATE"
    assert closed["tasks"]["CU33"]["invented_geometry"] is False
    assert closed["tasks"]["CU33"]["measurement_authorized"] is False

    internals = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=outer + (
            (40.0, 50.0, 80.0, 50.0),
            (40.0, 58.0, 80.0, 58.0),
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert internals["tasks"]["CU32"]["status"] == "CANDIDATE"
    assert internals["tasks"]["CU32"]["reason"] == (
        "recovered_internal_walls_from_authenticated_faces"
    )
    assert internals["tasks"]["CU32"]["measurement_authorized"] is False
    assert internals["tasks"]["CU32"]["commercial_publishable"] is False

    unpaired = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=outer + ((40.0, 50.0, 80.0, 50.0),),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert unpaired["tasks"]["CU32"]["status"] == "ABSTAINED"
    assert "not_invented" in unpaired["tasks"]["CU32"]["reason"]

    stub = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=outer + ((50.0, 10.0, 50.0, 22.0),),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert stub["tasks"]["CU34"]["status"] == "CANDIDATE"
    assert stub["tasks"]["CU34"]["invented_geometry"] is False
    assert stub["tasks"]["CU35"]["status"] == "CANDIDATE"
    assert stub["tasks"]["CU35"]["measurement_authorized"] is False

    isolated_short = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=((20.0, 20.0, 40.0, 20.0),),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert isolated_short["tasks"]["CU34"]["status"] == "ABSTAINED"
    assert isolated_short["tasks"]["CU35"]["status"] == "ABSTAINED"

    pier_and_fixture = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=outer + (
            (50.0, 10.0, 50.0, 22.0),
            (60.0, 60.0, 72.0, 60.0),
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert pier_and_fixture["tasks"]["CU35"]["status"] == "CANDIDATE"
    assert "furniture" in pier_and_fixture["tasks"]["CU35"]["reason"]
    assert pier_and_fixture["tasks"]["CU35"]["commercial_publishable"] is False
    assert pier_and_fixture["tasks"]["CU36"]["invented_geometry"] is False
    assert pier_and_fixture["tasks"]["CU36"]["measurement_authorized"] is False
    assert pier_and_fixture["tasks"]["CU39"]["status"] == "ABSTAINED"
    assert pier_and_fixture["tasks"]["CU64"]["status"] == "CANDIDATE"
    assert pier_and_fixture["tasks"]["CU67"]["status"] == "ABSTAINED"
    assert pier_and_fixture["tasks"]["CU79"]["status"] == "ABSTAINED"
    assert pier_and_fixture["tasks"]["CU79"]["commercial_publishable"] is False
    diagonal = compile_cursor_raster_recognition(
        (),
        source_sha256="f" * 64,
        page_index=0,
        native_vector_segments=outer + ((20.0, 20.0, 90.0, 80.0),),
        native_vector_openings=(
            {"trace_opening_id": "d1", "kind": "window", "bounds_pdf_pts": (40.0, 8.0, 70.0, 12.0)},
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert diagonal["tasks"]["CU39"]["status"] == "CANDIDATE"
    assert diagonal["tasks"]["CU39"]["measurement_authorized"] is False
    assert diagonal["tasks"]["CU52"]["status"] == "CANDIDATE"
    assert diagonal["tasks"]["CU60"]["status"] == "CANDIDATE"
    consume_params = inspect.signature(
        cursor_open_plan_section_consume_from_claim
    ).parameters
    assert tuple(consume_params) == (
        "claim",
        "canonical_floor_id",
        "proposed_room_label",
        "corroborated_figured_area_m2",
    )


def test_cu31_cu80_vector_only_stage_and_opening_kinds():
    outer = (
        (10.0, 10.0, 110.0, 10.0),
        (110.0, 10.0, 110.0, 110.0),
        (10.0, 110.0, 110.0, 110.0),
        (10.0, 10.0, 10.0, 110.0),
    )
    stage = run_cursor_raster_recognition_stage(
        png_bytes=None,
        source_sha256="a" * 64,
        page_index=0,
        native_vector_segments=outer,
        native_vector_openings=(
            {"trace_opening_id": "h1", "kind": "hinged", "bounds_pdf_pts": (40.0, 8.0, 55.0, 12.0)},
            {"trace_opening_id": "c1", "kind": "cavity slider", "bounds_pdf_pts": (70.0, 8.0, 90.0, 12.0)},
            {"trace_opening_id": "r1", "kind": "robe slider", "bounds_pdf_pts": (20.0, 108.0, 40.0, 112.0)},
            {"trace_opening_id": "w1", "kind": "window", "bounds_pdf_pts": (40.0, 108.0, 70.0, 112.0)},
        ),
        source_words=(
            {"text": "2100", "bbox": (42.0, 100.0, 60.0, 108.0), "page_index": 0, "block_no": 1},
        ),
        max_raster_axis_segments=(),
    )
    assert stage["measurement_authorized"] is False
    assert stage["commercial_publishable"] is False
    assert stage["tasks"]["CU31"]["status"] == "CANDIDATE"
    assert stage["tasks"]["CU55"]["status"] == "CANDIDATE"
    assert stage["tasks"]["CU56"]["status"] == "CANDIDATE"
    assert stage["tasks"]["CU58"]["status"] == "CANDIDATE"
    assert stage["tasks"]["CU58"]["measurement_authorized"] is False
    src = open("pb_planreader_pdf_extractor.py", encoding="utf-8").read()
    assert "CU01–CU80" in src or "CU01-CU80" in src
    assert "png_bytes=None" in src
    assert "native_vector_openings=openings_by_page.get(plan_page, ())" in src


def test_attach_recompiles_cu31_cu80_from_native_vectors_without_raster_primitives():
    receipt = {
        "source_sha256": "b" * 64,
        "page_index": 0,
        "evidence_geometries": [],
        "native_vector_segments": [
            [10.0, 10.0, 110.0, 10.0],
            [110.0, 10.0, 110.0, 110.0],
            [10.0, 110.0, 110.0, 110.0],
            [10.0, 10.0, 10.0, 110.0],
        ],
        "tasks": {},
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    model = {
        "source_sha256": "b" * 64,
        "page_index": 0,
        "trace_model_id": "tm-vec",
        "walls": [],
        "openings": [
            {"trace_opening_id": "h1", "kind": "hinged", "bounds_pdf_pts": (40.0, 8.0, 55.0, 12.0)},
            {"trace_opening_id": "c1", "kind": "cavity_slider", "bounds_pdf_pts": (70.0, 8.0, 90.0, 12.0)},
        ],
        "rooms": [],
    }
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": model,
            "trace_model_id": "tm-vec",
            "source_sha256": "b" * 64,
            "page_index": 0,
            "summary": {},
        })(),
        receipt,
    )
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    assert receipt["tasks"]["CU31"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU55"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU55"]["measurement_authorized"] is False
    assert sidecar["handoff"].get("measurement_authorized") is not True


def test_cu01_corroborates_max_inside_face_without_selecting():
    faces = _box_faces()
    receipt = compile_cursor_raster_recognition(
        faces,
        source_sha256="d" * 64,
        page_index=1,
        max_inside_face_candidate={
            "status": "CANDIDATE",
            "reason": "raster_closed_inside_face_candidate_unverified",
        },
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="d" * 64,
        ),
    )
    assert receipt["tasks"]["CU01"]["status"] == "CANDIDATE"
    assert "not_selection" in receipt["tasks"]["CU01"]["reason"]
    assert receipt["tasks"]["CU01"]["measurement_authorized"] is False


def test_attach_consumes_max_inside_face_from_canonical_summary():
    faces = _box_faces()
    receipt = compile_cursor_raster_recognition(
        faces,
        source_sha256="d" * 64,
        page_index=1,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="d" * 64,
        ),
    )
    assert receipt["tasks"]["CU01"]["reason"] == (
        "perimeter_selection_owned_by_max_no_candidate_supplied"
    )
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": {"walls": [], "openings": [], "rooms": [], "trace_model_id": "tm"},
            "trace_model_id": "tm",
            "source_sha256": "d" * 64,
            "page_index": 1,
            "summary": {
                "raster_source_trace": {
                    "inside_face_candidate": {
                        "status": "CANDIDATE",
                        "reason": "raster_closed_inside_face_candidate_unverified",
                    }
                }
            },
        })(),
        receipt,
    )
    assert sidecar["max_inside_face_consumed"] is True
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    section = sidecar["open_plan_section_evidence"]
    assert section["use_section_label_as_floor_polygon_target"] is False
    assert section["section_label_is_not_exclusive_room"] is True
    assert section["unique_floor_mark_bind_allowed"] is False
    assert section["tgt_in_floor_unique_bind_forbidden"] is True
    assert section["target_box_used_as_room_polygon"] is False
    assert section["use_floor_in_tgt_only"] is True
    assert section["min_parent_cover"] == 0.95
    assert section["min_box_cover"] == 0.15
    assert section["skip_half_cover_unique_bind"] is True
    assert section["section_boundary_ambiguous"] is True
    assert section["independent_section_quantity_allowed"] is False
    assert section["use_figured_box_as_room_polygon"] is False
    assert section["use_corroborated_figured_area_as_section"] is False
    assert section["drop_occurrence_after_skip"] is False
    assert section["mutates_canonical_walls_openings_rooms"] is False
    assert "not_selection" in receipt["tasks"]["CU01"]["reason"]
    assert sidecar["handoff"]["mutates_canonical_walls_openings_rooms"] is False
    competing = corroborate_max_inside_face_on_receipt(
        {
            "tasks": {
                "CU01": {"status": "ABSTAINED", "reason": "x"},
                "CU18": {"status": "ABSTAINED", "competing_candidate_count": 2},
            }
        },
        {"status": "ABSTAINED", "reason": "competing_closed_regions"},
    )
    assert competing["tasks"]["CU01"]["status"] == "ABSTAINED"
    assert competing["tasks"]["CU01"]["reason"] == (
        "max_inside_face_competing_regions_cursor_does_not_select"
    )


def test_attach_recompiles_cu30_bind_from_canonical_walls():
    faces = (
        _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 90.0, 10.0)),
        _prim(RASTER_WALL_BAND_END, (10.0, 10.0, 10.0, 18.0)),
    )
    receipt = compile_cursor_raster_recognition(
        faces,
        source_sha256="e" * 64,
        page_index=2,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert receipt["max_canonical_handoff"]["bound_wall_count"] == 0
    model = {
        "source_sha256": "e" * 64,
        "page_index": 2,
        "trace_model_id": "tm1",
        "walls": [
            {
                "trace_wall_id": "w-unique",
                "bounds_pdf_pts": (0.0, 0.0, 100.0, 20.0),
            }
        ],
        "openings": [],
        "rooms": [{"trace_room_id": "r1"}],
        "producer": "pb_layered_wall_doorway_room_ring_shadow.build_layered_wall_doorway_room_rings",
    }
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": model,
            "trace_model_id": "tm1",
            "source_sha256": "e" * 64,
            "page_index": 2,
            "summary": {},
        })(),
        receipt,
    )
    assert sidecar["handoff"]["bound_wall_count"] == 1
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    assert model["walls"][0]["trace_wall_id"] == "w-unique"
    assert receipt["tasks"]["CU30"]["status"] == "CANDIDATE"


def test_cu30_unique_bind_does_not_mutate_canonical_model():
    faces = (
        _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 90.0, 10.0)),
        _prim(RASTER_WALL_BAND_END, (10.0, 10.0, 10.0, 18.0)),
    )
    model = {
        "source_sha256": "e" * 64,
        "page_index": 2,
        "trace_model_id": "tm1",
        "walls": [
            {
                "trace_wall_id": "w-unique",
                "bounds_pdf_pts": (0.0, 0.0, 100.0, 20.0),
            }
        ],
        "openings": [],
        "rooms": [{"trace_room_id": "r1"}],
        "producer": "pb_layered_wall_doorway_room_ring_shadow.build_layered_wall_doorway_room_rings",
    }
    before = (tuple(model["walls"][0]["bounds_pdf_pts"]), len(model["walls"]))
    receipt = compile_cursor_raster_recognition(
        faces,
        source_sha256="e" * 64,
        page_index=2,
        canonical_model=model,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert model["walls"][0]["bounds_pdf_pts"] == list(before[0]) or tuple(
        model["walls"][0]["bounds_pdf_pts"]
    ) == before[0]
    assert len(model["walls"]) == before[1]
    handoff = receipt["max_canonical_handoff"]
    assert handoff["mutates_canonical_walls_openings_rooms"] is False
    assert handoff["bound_wall_count"] == 1
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": model,
            "trace_model_id": "tm1",
            "source_sha256": "e" * 64,
            "page_index": 2,
        })(),
        receipt,
    )
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    assert sidecar["canonical_wall_count_unchanged"] == 1
    assert sidecar["canonical_room_count_unchanged"] == 1
    assert receipt["tasks"]["CU30"]["status"] == "CANDIDATE"


def test_cu30_ambiguous_host_does_not_pick_nearest():
    face = _prim(RASTER_WALL_BAND_FACE, (50.0, 10.0, 90.0, 10.0))
    model = {
        "source_sha256": "f" * 64,
        "page_index": 0,
        "walls": [
            {"trace_wall_id": "w1", "bounds_pdf_pts": (0.0, 0.0, 100.0, 20.0)},
            {"trace_wall_id": "w2", "bounds_pdf_pts": (40.0, 0.0, 120.0, 20.0)},
        ],
        "openings": [],
        "rooms": [],
    }
    receipt = compile_cursor_raster_recognition(
        (face,),
        source_sha256="f" * 64,
        page_index=0,
        canonical_model=model,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert receipt["max_canonical_handoff"]["bound_wall_count"] == 0
    assert receipt["max_canonical_handoff"]["ambiguous_wall_binds"] == 1


def test_stage_without_png_or_primitives_fail_closed():
    receipt = run_cursor_raster_recognition_stage(
        source_sha256="a" * 64,
        page_index=0,
        dpi=None,
        source_image_sha256="a" * 64,
    )
    assert receipt["measurement_authorized"] is False
    assert receipt["tasks"]["CU01"]["status"] == "ABSTAINED"
    no_dpi = run_cursor_raster_recognition_stage(
        png_bytes=b"not-a-png",
        dpi=None,
        source_sha256="a" * 64,
        page_index=0,
        source_image_sha256="a" * 64,
    )
    assert no_dpi["status"] == "ABSTAINED"
    assert no_dpi["reason"] == "raster_png_without_authenticated_dpi"
    assert no_dpi["invented_geometry"] is False
    assert no_dpi["raster_primitive_detector_constants"]["max_primitives"] == 20_000
    bad_png = run_cursor_raster_recognition_stage(
        png_bytes=b"not-a-png",
        dpi=144,
        source_sha256="a" * 64,
        page_index=0,
        source_image_sha256="a" * 64,
        matrix_abcd=(2.0, 0.0, 0.0, 2.0),
    )
    assert bad_png["status"] == "ABSTAINED"
    assert "detection_exception" in bad_png["reason"]
    assert bad_png["commercial_publishable"] is False
    assert bad_png["official_frozen120_score_change"] == 0


def test_t_junction_and_short_return_and_damaged_gap():
    host = _prim(RASTER_WALL_BAND_FACE, (0.0, 40.0, 100.0, 40.0))
    tee = _prim(RASTER_WALL_BAND_FACE, (50.0, 40.0, 50.0, 80.0))
    stub = _prim(RASTER_WALL_BAND_FACE, (50.0, 80.0, 60.0, 80.0))
    pier = _prim(RASTER_WALL_BAND_END, (50.0, 40.0, 50.0, 48.0))
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 10.0, 30.0, 10.0))
    right = _prim(RASTER_WALL_BAND_FACE, (50.0, 10.0, 80.0, 10.0))
    receipt = compile_cursor_raster_recognition(
        (host, tee, stub, pier, left, right),
        source_sha256="2" * 64,
        page_index=0,
    )
    assert receipt["tasks"]["CU12"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU04"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU16"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU25"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU21"]["status"] == "ABSTAINED"


def test_window_swing_slider_kind_evidence_handed_to_max_not_authorized():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    window = _prim(RASTER_LINE_RUN, (70.0, 19.0, 70.0, 21.0))
    swing = _prim(RASTER_THIN_INK_RUN, (40.0, 20.0, 48.0, 28.0))
    track = _prim(RASTER_THIN_INK_RUN, (40.0, 18.0, 56.0, 18.0))
    far = _prim(RASTER_THIN_INK_RUN, (200.0, 5.0, 220.0, 5.0))
    receipt = compile_cursor_raster_recognition(
        (left, right, partner, window, swing, track, far),
        source_sha256="3" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="3" * 64,
        ),
    )
    tasks = receipt["tasks"]
    assert tasks["CU21"]["status"] == "CANDIDATE"
    assert tasks["CU22"]["status"] == "CANDIDATE"
    assert tasks["CU23"]["status"] == "CANDIDATE"
    assert tasks["CU24"]["status"] == "CANDIDATE"
    kind = receipt["max_canonical_handoff"]["opening_kind_evidence"]
    assert kind["kind_authorized"] is False
    assert kind["measurement_authorized"] is False
    assert kind["commercial_publishable"] is False
    assert kind["doorway_interruptions_pdf_pts"]
    assert kind["window_frames_pdf_pts"]
    assert kind["door_leaf_or_swing_pdf_pts"]
    assert kind["slider_tracks_pdf_pts"]


def test_cu02_corroborates_max_axis_segments_and_hands_structural_evidence():
    faces = _box_faces()
    receipt = compile_cursor_raster_recognition(
        faces,
        source_sha256="5" * 64,
        page_index=0,
        max_raster_axis_segments=((10.0, 10.0, 110.0, 10.0),),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="5" * 64,
        ),
    )
    assert receipt["tasks"]["CU02"]["status"] == "CANDIDATE"
    assert "not_wall_authority" in receipt["tasks"]["CU02"]["reason"]
    structure = receipt["max_canonical_handoff"]["structural_evidence"]
    assert structure["wall_authority"] is False
    assert structure["measurement_authorized"] is False
    assert structure["wall_band_faces_pdf_pts"]
    live = compile_cursor_raster_recognition(
        faces,
        source_sha256="5" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="5" * 64,
        ),
    )
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": {
                "walls": [], "openings": [], "rooms": [],
                "trace_model_id": "tm", "source_sha256": "5" * 64, "page_index": 0,
            },
            "trace_model_id": "tm",
            "source_sha256": "5" * 64,
            "page_index": 0,
            "summary": {
                "raster_source_trace": {
                    "candidate_axis_segments_pdf_pts": [[10.0, 10.0, 110.0, 10.0]],
                }
            },
        })(),
        live,
    )
    assert "not_wall_authority" in live["tasks"]["CU02"]["reason"]
    assert sidecar["structural_evidence"]["wall_authority"] is False
    assert sidecar["structural_evidence"]["wall_band_faces_pdf_pts"]


def test_cu14_competing_thickness_and_cu07_overlaps_not_resolved():
    wide = (
        _prim(RASTER_WALL_BAND_FACE, (0.0, 10.0, 80.0, 10.0)),
        _prim(RASTER_WALL_BAND_FACE, (0.0, 18.0, 80.0, 18.0)),
    )
    narrow = (
        _prim(RASTER_WALL_BAND_FACE, (0.0, 40.0, 80.0, 40.0)),
        _prim(RASTER_WALL_BAND_FACE, (0.0, 44.0, 80.0, 44.0)),
    )
    overlap_b = _prim(RASTER_WALL_BAND_FACE, (0.0, 10.2, 50.0, 10.2))
    receipt = compile_cursor_raster_recognition(
        wide + narrow + (overlap_b,),
        source_sha256="6" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="6" * 64,
        ),
    )
    assert receipt["tasks"]["CU14"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU14"]["competing_candidate_count"] >= 2
    assert receipt["tasks"]["CU07"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU07"]["competing_candidate_count"] >= 1
    thickness = receipt["max_canonical_handoff"]["thickness_evidence"]
    coverage = receipt["max_canonical_handoff"]["coverage_evidence"]
    assert thickness["thickness_step_resolved_by_nearest"] is False
    assert thickness["wall_authority"] is False
    assert coverage["silent_merge"] is False
    assert coverage["wall_authority"] is False


def test_lookalike_annotation_is_not_window_swing_or_slider():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    far_arc = _prim(RASTER_THIN_INK_RUN, (200.0, 5.0, 208.0, 13.0))
    far_mullion = _prim(RASTER_LINE_RUN, (180.0, 80.0, 180.0, 88.0))
    far_track = _prim(RASTER_THIN_INK_RUN, (200.0, 18.0, 220.0, 18.0))
    receipt = compile_cursor_raster_recognition(
        (left, right, partner, far_arc, far_mullion, far_track),
        source_sha256="7" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="7" * 64,
        ),
    )
    assert receipt["tasks"]["CU21"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU25"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU22"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU23"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU24"]["status"] == "ABSTAINED"
    kind = receipt["max_canonical_handoff"]["opening_kind_evidence"]
    assert kind["kind_authorized"] is False
    assert kind["window_frames_pdf_pts"] == []
    assert kind["door_leaf_or_swing_pdf_pts"] == []
    assert kind["slider_tracks_pdf_pts"] == []


def test_cu08_recovers_native_vector_segment_overlay_without_inventing():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    receipt = compile_cursor_raster_recognition(
        (left, right, partner),
        source_sha256="4" * 64,
        page_index=0,
        native_vector_segments=((40.0, 20.0, 56.0, 20.0),),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="4" * 64, matrix_abcd=(2.0, 0.0, 0.0, 2.0),
        ),
    )
    assert receipt["tasks"]["CU08"]["status"] == "CANDIDATE"
    assert "preserved" in receipt["tasks"]["CU08"]["reason"]
    assert receipt["tasks"]["CU09"]["status"] == "CANDIDATE"
    assert receipt["invented_geometry"] is False
    recovered = native_vector_segments_from_page_drawings(
        [{"items": [("l", (40.0, 20.0), (56.0, 20.0))]}],
    )
    assert recovered == ((40.0, 20.0, 56.0, 20.0),)


def test_input_order_invariance():
    a = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    b = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    c = _prim(RASTER_THIN_INK_RUN, (200.0, 5.0, 220.0, 5.0))
    r1 = compile_cursor_raster_recognition(
        (a, b, c), source_sha256="1" * 64, page_index=0,
    )
    r2 = compile_cursor_raster_recognition(
        (c, b, a), source_sha256="1" * 64, page_index=0,
    )
    assert r1["receipt_id"] == r2["receipt_id"]
    assert r1["tasks"]["CU05"]["geometries_pdf_pts"] == r2["tasks"]["CU05"]["geometries_pdf_pts"]


def test_registration_scale_recovers_existing_detector_and_skips_skew():
    assert registration_scale_from_authenticated_matrix(144, (2.0, 0.0, 0.0, 2.0)) == (1.0, 1.0)
    assert registration_scale_from_authenticated_matrix(72, (2.0, 0.0, 0.0, 2.0)) == (2.0, 2.0)
    assert registration_scale_from_authenticated_matrix(144, (2.0, 0.5, 0.0, 2.0)) is None
    assert registration_scale_from_authenticated_matrix(144, (2.0, 0.0, 0.0, 3.0)) is None
    anisotropic = authenticate_raster_vector_registration(
        dpi=144, source_image_sha256="a" * 64, matrix_abcd=(2.0, 0.0, 0.0, 3.0),
    )
    assert anisotropic.task_id == "CU10"
    assert anisotropic.reason == "anisotropic_raster_registration_not_uniform"
    skipped = run_cursor_raster_recognition_stage(
        png_bytes=b"not-a-png",
        dpi=144,
        source_sha256="a" * 64,
        page_index=0,
        source_image_sha256="a" * 64,
        matrix_abcd=(2.0, 0.5, 0.0, 2.0),
    )
    assert skipped["tasks"]["CU10"]["status"] == "ABSTAINED"
    assert "detection_exception" not in skipped.get("reason", "")
    assert skipped["measurement_authorized"] is False


def test_translation_invariance_and_recovered_detector_lineage():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    swing = _prim(RASTER_THIN_INK_RUN, (40.0, 20.0, 48.0, 28.0))

    def _shift(prim, dx, dy):
        x0, y0, x1, y1 = prim.geometry_pt
        return _prim(prim.primitive_kind, (x0 + dx, y0 + dy, x1 + dx, y1 + dy))

    base = (left, right, partner, swing)
    moved = tuple(_shift(p, 40.0, -15.0) for p in base)
    r1 = compile_cursor_raster_recognition(base, source_sha256="8" * 64, page_index=0)
    r2 = compile_cursor_raster_recognition(moved, source_sha256="8" * 64, page_index=0)
    assert r1["tasks"]["CU05"]["status"] == r2["tasks"]["CU05"]["status"] == "CANDIDATE"
    g1 = tuple(r1["tasks"]["CU05"]["geometries_pdf_pts"][0])
    g2 = tuple(r2["tasks"]["CU05"]["geometries_pdf_pts"][0])
    assert abs((g1[2] - g1[0]) - (g2[2] - g2[0])) < 1e-9
    assert r1["tasks"]["CU21"]["status"] == r2["tasks"]["CU21"]["status"] == "CANDIDATE"
    assert r1["tasks"]["CU27"]["status"] == "CANDIDATE"
    kind = r1["max_canonical_handoff"]["opening_kind_evidence"]
    assert kind["topology_only_doorway_pdf_pts"]
    assert kind["kind_authorized"] is False
    assert r1["raster_primitive_schema_version"] == RASTER_OPENING_PRIMITIVE_SCHEMA_VERSION
    assert r1["raster_primitive_detector_version"] == RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION
    constants = r1["raster_primitive_detector_constants"]
    assert constants["max_primitives"] == 20_000
    assert constants["source_snap_pt_unused_as_join"] == 2.5
    assert constants["band_min_run_pt"] == 4.0
    assert r1["official_frozen120_score_change"] == 0
    assert r1["max_canonical_handoff"]["unresolved_task_ids"] == sorted(
        r1["max_canonical_handoff"]["unresolved_task_ids"]
    )


def test_source_words_are_typed_negatives_not_openings_or_walls():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    label = _prim(RASTER_THIN_INK_RUN, (40.0, 20.0, 48.0, 28.0))
    receipt = compile_cursor_raster_recognition(
        (left, right, partner, label),
        source_sha256="a" * 64,
        page_index=0,
        source_words=((38.0, 18.0, 50.0, 30.0, "1200"),),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="a" * 64,
        ),
    )
    assert "annotation_not_walls" in receipt["tasks"]["CU06"]["reason"]
    assert receipt["tasks"]["CU23"]["status"] == "ABSTAINED"
    assert receipt["tasks"]["CU02"]["status"] == "CANDIDATE"
    assert receipt["source_word_bboxes_pdf_pts"]


def test_scale_metamorphic_and_parallel_faces_are_not_t_junctions():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    angled = _prim(RASTER_WALL_BAND_FACE, (10.0, 40.0, 40.0, 70.0))

    def _scale(prim, k):
        x0, y0, x1, y1 = prim.geometry_pt
        return _prim(prim.primitive_kind, (x0 * k, y0 * k, x1 * k, y1 * k))

    base = (left, right, partner, angled)
    scaled = tuple(_scale(p, 2.0) for p in base)
    r1 = compile_cursor_raster_recognition(base, source_sha256="b" * 64, page_index=0)
    r2 = compile_cursor_raster_recognition(scaled, source_sha256="b" * 64, page_index=0)
    g1 = tuple(r1["tasks"]["CU05"]["geometries_pdf_pts"][0])
    g2 = tuple(r2["tasks"]["CU05"]["geometries_pdf_pts"][0])
    assert abs((g2[2] - g2[0]) - 2.0 * (g1[2] - g1[0])) < 1e-9
    assert r1["tasks"]["CU12"]["status"] == "ABSTAINED"
    assert r1["tasks"]["CU17"]["status"] == "CANDIDATE"
    assert "not_orthogonalised" in r1["tasks"]["CU17"]["reason"]
    assert r1["invented_geometry"] is False


def test_cu15_paired_faces_are_double_line_not_single_drafting():
    receipt = compile_cursor_raster_recognition(
        _box_faces(),
        source_sha256="9" * 64,
        page_index=0,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="9" * 64,
        ),
    )
    assert receipt["tasks"]["CU15"]["status"] == "CANDIDATE"
    assert "double_line" in receipt["tasks"]["CU15"]["reason"]
    assert receipt["tasks"]["CU15"]["geometries_pdf_pts"]
    assert receipt["max_canonical_handoff"]["thickness_evidence"]["wall_authority"] is False
    assert receipt["max_canonical_handoff"]["thickness_evidence"]["double_line_face_pdf_pts"]


def test_live_png_stage_recovers_existing_primitive_sheet():
    gray = np.full((220, 440), 255, np.uint8)
    cv2.rectangle(gray, (20, 80), (160, 90), 0, -1)
    cv2.rectangle(gray, (240, 80), (400, 90), 0, -1)
    cv2.line(gray, (160, 83), (240, 83), 0, 1)
    ok, encoded = cv2.imencode(".png", gray)
    assert ok
    png = bytes(encoded)
    sha = hashlib.sha256(png).hexdigest()
    scale = 200.0 / 72.0
    receipt = run_cursor_raster_recognition_stage(
        png_bytes=png,
        dpi=200,
        source_sha256=sha,
        page_index=0,
        source_image_sha256=sha,
        matrix_abcd=(scale, 0.0, 0.0, scale),
    )
    assert receipt["tasks"]["CU09"]["status"] == "CANDIDATE"
    assert receipt["measurement_authorized"] is False
    assert receipt["commercial_publishable"] is False
    assert receipt["official_frozen120_score_change"] == 0
    assert receipt["primitive_counts"]["wall_band_face"] >= 1
    assert receipt["raster_primitive_detector_version"] == (
        RASTER_OPENING_PRIMITIVE_DETECTOR_VERSION
    )


def test_extractor_large_raster_gate_recovers_existing_page_image_rule():
    from pb_planreader_pdf_extractor import GenericPlanReaderExtractor

    small = fitz.open()
    small_page = small.new_page()
    small_ok, small_png = cv2.imencode(".png", np.zeros((20, 20), np.uint8))
    assert small_ok
    small_page.insert_image(small_page.rect, stream=bytes(small_png))
    assert GenericPlanReaderExtractor._page_has_large_raster(small_page) is False
    small.close()

    large = fitz.open()
    large_page = large.new_page()
    large_ok, large_png = cv2.imencode(".png", np.zeros((400, 400), np.uint8))
    assert large_ok
    large_page.insert_image(large_page.rect, stream=bytes(large_png))
    assert GenericPlanReaderExtractor._page_has_large_raster(large_page) is True
    large.close()


def test_split_rotation_unrelated_content_invariance_and_thickness_spacings():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    split_left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 20.0, 20.0))
    split_mid = _prim(RASTER_WALL_BAND_FACE, (20.0, 20.0, 40.0, 20.0))
    far = _prim(RASTER_THIN_INK_RUN, (400.0, 400.0, 420.0, 400.0))
    base = (left, right, partner)
    split = (split_left, split_mid, right, partner)
    unrelated = base + (far,)

    def _rot90(prim):
        x0, y0, x1, y1 = prim.geometry_pt
        return _prim(prim.primitive_kind, (-y0, x0, -y1, x1))

    r_base = compile_cursor_raster_recognition(base, source_sha256="c" * 64, page_index=0)
    r_split = compile_cursor_raster_recognition(split, source_sha256="c" * 64, page_index=0)
    r_extra = compile_cursor_raster_recognition(unrelated, source_sha256="c" * 64, page_index=0)
    r_rot = compile_cursor_raster_recognition(
        tuple(_rot90(p) for p in base), source_sha256="c" * 64, page_index=0,
    )
    gap = tuple(r_base["tasks"]["CU05"]["geometries_pdf_pts"][0])
    split_gap = tuple(r_split["tasks"]["CU05"]["geometries_pdf_pts"][0])
    extra_gap = tuple(r_extra["tasks"]["CU05"]["geometries_pdf_pts"][0])
    rot_gap = tuple(r_rot["tasks"]["CU05"]["geometries_pdf_pts"][0])
    assert abs((split_gap[2] - split_gap[0]) - (gap[2] - gap[0])) < 1e-9
    assert tuple(extra_gap) == gap
    assert abs(math.hypot(rot_gap[2] - rot_gap[0], rot_gap[3] - rot_gap[1]) - (gap[2] - gap[0])) < 1e-9
    assert r_base["invented_geometry"] is False
    assert r_split["invented_geometry"] is False
    assert r_extra["tasks"]["CU29"]["status"] == "CANDIDATE"
    coverage = r_extra["max_canonical_handoff"]["coverage_evidence"]
    assert RASTER_WALL_BAND_FACE in coverage["style_kinds"]
    assert RASTER_THIN_INK_RUN in coverage["style_kinds"]
    wide = (
        _prim(RASTER_WALL_BAND_FACE, (0.0, 10.0, 80.0, 10.0)),
        _prim(RASTER_WALL_BAND_FACE, (0.0, 18.0, 80.0, 18.0)),
        _prim(RASTER_WALL_BAND_FACE, (0.0, 40.0, 80.0, 40.0)),
        _prim(RASTER_WALL_BAND_FACE, (0.0, 44.0, 80.0, 44.0)),
    )
    thick = compile_cursor_raster_recognition(wide, source_sha256="d" * 64, page_index=0)
    spacings = thick["max_canonical_handoff"]["thickness_evidence"]["thickness_step_spacings_pt"]
    assert spacings == sorted(spacings)
    assert len(spacings) >= 2
    assert thick["max_canonical_handoff"]["thickness_evidence"]["thickness_step_resolved_by_nearest"] is False


def test_native_rect_edges_and_memory_bounded_dpi_and_no_mutation():
    from pb_planreader_pdf_extractor import GenericPlanReaderExtractor

    segs = native_vector_segments_from_page_drawings(
        [{"items": [("re", (40.0, 19.0, 56.0, 21.0))]}],
    )
    assert len(segs) == 4
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    prims = [left, right, partner]
    before = tuple(p.geometry_pt for p in prims)
    receipt = compile_cursor_raster_recognition(
        prims,
        source_sha256="e" * 64,
        page_index=0,
        native_vector_segments=segs,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="e" * 64,
        ),
    )
    assert tuple(p.geometry_pt for p in prims) == before
    assert receipt["tasks"]["CU08"]["status"] == "CANDIDATE"
    assert "preserved" in receipt["tasks"]["CU08"]["reason"]
    assert receipt["invented_geometry"] is False
    doc = fitz.open()
    page = doc.new_page(width=2000, height=2000)
    dpi = GenericPlanReaderExtractor._memory_bounded_ocr_dpi(page, preferred_dpi=144)
    assert dpi <= 144
    assert dpi >= 60
    doc.close()


def test_cu30_normalizes_unordered_bounds_and_polygon_aabb():
    face = _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 90.0, 10.0))
    reversed_model = {
        "source_sha256": "f" * 64,
        "page_index": 0,
        "walls": [{
            "trace_wall_id": "w-rev",
            "bounds_pdf_pts": (100.0, 20.0, 0.0, 0.0),
        }],
        "openings": [],
        "rooms": [],
    }
    r1 = compile_cursor_raster_recognition(
        (face,),
        source_sha256="f" * 64,
        page_index=0,
        canonical_model=reversed_model,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert r1["max_canonical_handoff"]["bound_wall_count"] == 1
    poly_model = {
        "source_sha256": "f" * 64,
        "page_index": 0,
        "walls": [{
            "trace_wall_id": "w-poly",
            "polygon_pdf_pts": ((0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0)),
        }],
        "openings": [],
        "rooms": [],
    }
    r2 = compile_cursor_raster_recognition(
        (face,),
        source_sha256="f" * 64,
        page_index=0,
        canonical_model=poly_model,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="f" * 64,
        ),
    )
    assert r2["max_canonical_handoff"]["bound_wall_count"] == 1
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    a = compile_cursor_raster_recognition(
        (left, right, partner), source_sha256="0" * 64, page_index=0,
    )
    b = compile_cursor_raster_recognition(
        (left, right, partner), source_sha256="0" * 64, page_index=0,
    )
    assert a["receipt_id"] == b["receipt_id"]
    assert a["tasks"]["CU05"]["geometries_pdf_pts"] == b["tasks"]["CU05"]["geometries_pdf_pts"]
    assert a["max_canonical_handoff"]["wall_binds"] == b["max_canonical_handoff"]["wall_binds"]


class _SourceQuad:
    def __init__(self, ul, ur, lr, ll):
        self.ul, self.ur, self.lr, self.ll = ul, ur, lr, ll


def test_cu08_unordered_opening_box_and_native_quad_polygon_overlay():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    reversed_opening = compile_cursor_raster_recognition(
        (left, right, partner),
        source_sha256="a" * 64,
        page_index=0,
        native_vector_openings=(
            {"trace_opening_id": "o-rev", "bounds_pdf_pts": (58.0, 24.0, 38.0, 16.0)},
        ),
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="a" * 64,
        ),
    )
    assert reversed_opening["tasks"]["CU08"]["status"] == "CANDIDATE"
    assert "preserved" in reversed_opening["tasks"]["CU08"]["reason"]
    poly_opening = compile_cursor_raster_recognition(
        (left, right, partner),
        source_sha256="a" * 64,
        page_index=0,
        native_vector_openings=(
            {
                "trace_opening_id": "o-poly",
                "polygon_pdf_pts": (
                    (38.0, 16.0), (58.0, 16.0), (58.0, 24.0), (38.0, 24.0),
                ),
            },
        ),
    )
    assert "preserved" in poly_opening["tasks"]["CU08"]["reason"]
    segs = native_vector_segments_from_page_drawings(
        [{
            "items": [(
                "qu",
                _SourceQuad((40.0, 19.0), (56.0, 19.0), (56.0, 21.0), (40.0, 21.0)),
            )],
        }],
    )
    assert len(segs) == 4
    quad_overlay = compile_cursor_raster_recognition(
        (left, right, partner),
        source_sha256="a" * 64,
        page_index=0,
        native_vector_segments=segs,
    )
    assert "preserved" in quad_overlay["tasks"]["CU08"]["reason"]
    poly_segs = compile_cursor_raster_recognition(
        (left, right, partner),
        source_sha256="a" * 64,
        page_index=0,
        native_vector_segments=(
            {
                "polygon_pdf_pts": (
                    (40.0, 20.0), (48.0, 20.0), (56.0, 20.0),
                ),
            },
        ),
    )
    assert "preserved" in poly_segs["tasks"]["CU08"]["reason"]
    assert poly_segs["invented_geometry"] is False
    spacings = reversed_opening["max_canonical_handoff"]["thickness_evidence"][
        "thickness_step_spacings_pt"
    ]
    assert spacings == [] or min(spacings) >= 2.0


def test_cu10_anisotropic_survives_attach_and_unique_room_bind():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    skipped = run_cursor_raster_recognition_stage(
        png_bytes=b"not-a-png",
        dpi=144,
        source_sha256="c" * 64,
        page_index=0,
        source_image_sha256="c" * 64,
        matrix_abcd=(2.0, 0.0, 0.0, 3.0),
        primitives=(left, right, partner),
    )
    assert skipped["tasks"]["CU10"]["status"] == "ABSTAINED"
    assert "anisotropic" in skipped["tasks"]["CU10"]["reason"]
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": {
                "source_sha256": "c" * 64,
                "page_index": 0,
                "walls": [],
                "openings": [],
                "rooms": [{
                    "trace_room_id": "r-unique",
                    "bounds_pdf_pts": (36.0, 12.0, 60.0, 28.0),
                }],
            },
            "trace_model_id": "tm-r",
            "source_sha256": "c" * 64,
            "page_index": 0,
            "summary": {},
        })(),
        skipped,
    )
    assert skipped["tasks"]["CU10"]["status"] == "ABSTAINED"
    assert "anisotropic" in skipped["tasks"]["CU10"]["reason"]
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    assert sidecar["handoff"]["bound_room_count"] == 1
    assert sidecar["handoff"]["room_binds"][0]["trace_room_id"] == "r-unique"
    assert cursor_raster_handoff_live_status([sidecar]) == "candidate"
    assert cursor_raster_handoff_live_status([]) == "abstained"
    assert cursor_raster_handoff_live_status([{
        "handoff": {"status": "ABSTAINED"},
        "mutates_canonical_walls_openings_rooms": False,
    }]) == "abstained"
    words = compile_cursor_raster_recognition(
        (
            left, right, partner,
            _prim(RASTER_THIN_INK_RUN, (40.0, 20.0, 48.0, 28.0)),
        ),
        source_sha256="c" * 64,
        page_index=0,
        source_words=({
            "bbox": (50.0, 30.0, 38.0, 18.0),
        },),
    )
    assert "annotation_not_walls" in words["tasks"]["CU06"]["reason"]


def test_cu30_hex_sha_page_index_and_geometry_alias_replay():
    face = _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 90.0, 10.0))
    model = {
        "source_sha256": "AB" + "c" * 62,
        "page_index": "3",
        "walls": [{
            "trace_wall_id": "w-hex",
            "bounds_pdf_pts": (0.0, 0.0, 100.0, 20.0),
        }],
        "openings": [],
        "rooms": [],
    }
    receipt = compile_cursor_raster_recognition(
        (face,),
        source_sha256="ab" + "c" * 62,
        page_index=3,
        canonical_model=model,
    )
    assert receipt["max_canonical_handoff"]["bound_wall_count"] == 1
    assert receipt["max_canonical_handoff"]["reason"] != "canonical_trace_page_mismatch"
    alias_receipt = {
        "source_sha256": "ab" + "c" * 62,
        "page_index": 3,
        "evidence_geometries": [{
            "kind": RASTER_WALL_BAND_FACE,
            "geometry_pdf_pts": (10.0, 10.0, 90.0, 10.0),
        }],
        "tasks": {},
    }
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": model,
            "trace_model_id": "tm-hex",
            "source_sha256": "ab" + "c" * 62,
            "page_index": 3,
            "summary": {},
        })(),
        alias_receipt,
    )
    assert sidecar["handoff"]["bound_wall_count"] == 1
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    assert sidecar["physical_exterior_authenticated"] is False
    from pb_planreader_pdf_extractor import NATIVE_PAGE_FRAME_UNRESOLVED
    assert NATIVE_PAGE_FRAME_UNRESOLVED


def test_snap_sized_split_is_not_a_join_and_max_polygon_is_corroboration_only():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    near = _prim(RASTER_WALL_BAND_FACE, (42.4, 20.0, 80.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    snap = compile_cursor_raster_recognition(
        (left, near, partner), source_sha256="d" * 64, page_index=0,
    )
    assert snap["tasks"]["CU05"]["status"] == "ABSTAINED"
    assert snap["invented_geometry"] is False
    face = _prim(RASTER_WALL_BAND_FACE, (10.0, 10.0, 90.0, 10.0))
    receipt = compile_cursor_raster_recognition(
        (face,),
        source_sha256="d" * 64,
        page_index=0,
        max_inside_face_candidate={
            "status": "CANDIDATE",
            "reason": "raster_closed_inside_face_candidate_unverified",
            "polygon_pdf_pts": ((0.0, 0.0), (100.0, 0.0), (100.0, 80.0), (0.0, 80.0)),
            "boundary_source_evidence": {"source_page_index": 0},
            "physical_exterior_authenticated": True,
        },
    )
    assert receipt["tasks"]["CU01"]["status"] == "CANDIDATE"
    assert "not_selection" in receipt["tasks"]["CU01"]["reason"]
    assert len(receipt["tasks"]["CU01"]["geometries_pdf_pts"]) == 4
    assert receipt["max_canonical_handoff"]["max_boundary_source_evidence_present"] is True
    assert receipt["max_canonical_handoff"]["physical_exterior_authenticated"] is False
    mismatch = compile_cursor_raster_recognition(
        (face,),
        source_sha256="d" * 64,
        page_index=0,
        max_inside_face_candidate={
            "status": "CANDIDATE",
            "reason": "raster_closed_inside_face_candidate_unverified",
            "boundary_source_evidence": {
                "source_page_index": 7,
                "source_sha256": "d" * 64,
            },
        },
    )
    assert mismatch["tasks"]["CU01"]["status"] == "ABSTAINED"
    assert "identity_mismatch" in mismatch["tasks"]["CU01"]["reason"]
    lone = _prim(RASTER_WALL_BAND_FACE, (200.0, 200.0, 260.0, 200.0))
    mixed = compile_cursor_raster_recognition(
        _box_faces() + (lone,),
        source_sha256="d" * 64,
        page_index=0,
    )
    assert mixed["max_canonical_handoff"]["thickness_evidence"]["single_line_symbol_pdf_pts"]

    class _RasterTrace:
        def to_dict(self):
            return {
                "candidate_axis_segments_pdf_pts": [[10.0, 10.0, 90.0, 10.0]],
                "inside_face_candidate": {
                    "status": "CANDIDATE",
                    "reason": "raster_closed_inside_face_candidate_unverified",
                },
            }

    trace = type("T", (), {"summary": None, "raster_source_trace": _RasterTrace()})()
    assert max_inside_face_from_canonical_trace(trace)["status"] == "CANDIDATE"
    assert max_raster_axis_segments_from_canonical_trace(trace) == (
        (10.0, 10.0, 90.0, 10.0),
    )


def test_cu26_shared_pier_adjacent_gaps_are_not_kind_authority():
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 30.0, 20.0))
    mid = _prim(RASTER_WALL_BAND_FACE, (46.0, 20.0, 62.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (78.0, 20.0, 110.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 30.0, 28.0))
    pier = _prim(RASTER_WALL_BAND_END, (46.0, 20.0, 54.0, 20.0))
    chord_a = _prim(RASTER_LINE_RUN, (30.0, 20.0, 46.0, 20.0))
    chord_b = _prim(RASTER_LINE_RUN, (62.0, 20.0, 78.0, 20.0))
    receipt = compile_cursor_raster_recognition(
        (left, mid, right, partner, pier, chord_a, chord_b),
        source_sha256="e" * 64,
        page_index=0,
    )
    assert receipt["tasks"]["CU05"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU26"]["status"] == "CANDIDATE"
    assert receipt["tasks"]["CU26"]["observation_count"] >= 2
    assert receipt["max_canonical_handoff"]["opening_kind_evidence"][
        "kind_authorized"
    ] is False
    assert receipt["max_canonical_handoff"]["opening_kind_evidence"][
        "shared_pier_adjacent_openings_pdf_pts"
    ]


def test_lone_plan_finish_code_is_not_a_schedule_typed_negative():
    negatives = cursor_schedule_or_legend_code_typed_negatives(
        ((40.0, 20.0, 52.0, 28.0, "FT3", 1, 4, 0),),
        page_index=10,
    )
    assert negatives == ()
    receipt = compile_cursor_raster_recognition(
        _box_faces(),
        source_sha256="f" * 64,
        page_index=10,
        source_words=((40.0, 20.0, 52.0, 28.0, "FT3", 1, 4, 0),),
    )
    assert receipt["finish_mark_typed_negatives"] == []
    assert receipt["max_canonical_handoff"]["finish_mark_typed_negatives"][
        "unique_plan_occurrence"
    ] is False
    assert receipt["max_canonical_handoff"]["finish_mark_typed_negatives"][
        "measurement_authorized"
    ] is False


def test_same_line_finish_codes_are_schedule_typed_negatives_not_unique_marks():
    words = (
        (10.0, 20.0, 22.0, 28.0, "FT2", 3, 8, 0),
        (30.0, 20.0, 42.0, 28.0, "FT3", 3, 8, 1),
        (50.0, 20.0, 62.0, 28.0, "FT9", 3, 8, 2),
        (200.0, 80.0, 212.0, 88.0, "FT3", 4, 1, 0),
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(words, page_index=10)
    codes = tuple(row["code"] for row in negatives)
    assert codes == ("FT2", "FT3", "FT9")
    assert all(row["unique_plan_occurrence"] is False for row in negatives)
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (30.0, 20.0, 42.0, 28.0), negatives,
    ) is True
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (200.0, 80.0, 212.0, 88.0), negatives,
    ) is False
    receipt = compile_cursor_raster_recognition(
        _box_faces(),
        source_sha256="f" * 64,
        page_index=10,
        source_words=words,
        canonical_model={
            "source_sha256": "f" * 64,
            "page_index": 10,
            "walls": [],
            "openings": [],
            "rooms": [],
        },
    )
    assert "FT3" in receipt["max_canonical_handoff"]["finish_mark_typed_negatives"]["codes"]
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": {
                "source_sha256": "f" * 64,
                "page_index": 10,
                "walls": [],
                "openings": [],
                "rooms": [],
            },
            "source_sha256": "f" * 64,
            "page_index": 10,
            "summary": None,
        })(),
        receipt,
    )
    assert sidecar["finish_mark_typed_negatives"]["unique_plan_occurrence"] is False
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False


def test_extra_page_schedule_codes_do_not_change_this_page_receipts():
    plan_words = ((200.0, 80.0, 212.0, 88.0, "FT3", 4, 1, 0),)
    extra = (
        {
            "bbox": (10.0, 20.0, 22.0, 28.0),
            "text": "FT2",
            "page_id": "28",
            "line_no": 8,
            "block_no": 3,
        },
        {
            "bbox": (30.0, 20.0, 42.0, 28.0),
            "text": "FT3",
            "page_index": 27,
            "line_no": 8,
            "block_no": 3,
        },
    )
    left = _prim(RASTER_WALL_BAND_FACE, (0.0, 20.0, 40.0, 20.0))
    right = _prim(RASTER_WALL_BAND_FACE, (56.0, 20.0, 100.0, 20.0))
    partner = _prim(RASTER_WALL_BAND_FACE, (0.0, 28.0, 40.0, 28.0))
    thin = _prim(RASTER_THIN_INK_RUN, (40.0, 20.0, 48.0, 28.0))
    base = compile_cursor_raster_recognition(
        (left, right, partner, thin),
        source_sha256="a" * 64,
        page_index=10,
        source_words=plan_words,
    )
    mixed = compile_cursor_raster_recognition(
        (left, right, partner, thin),
        source_sha256="a" * 64,
        page_index=10,
        source_words=plan_words + extra,
    )
    assert base["tasks"]["CU05"] == mixed["tasks"]["CU05"]
    assert base["tasks"]["CU06"] == mixed["tasks"]["CU06"]
    assert mixed["finish_mark_typed_negatives"] == []
    assert cursor_schedule_or_legend_code_typed_negatives(
        extra, page_index=10,
    ) == ()


def test_mixed_floor_and_wall_codes_in_a_room_stack_are_not_schedule_columns():
    words = (
        (10.0, 20.0, 22.0, 28.0, "WA03", 1, 1, 0),
        (10.0, 40.0, 22.0, 48.0, "WA04", 1, 2, 0),
        (10.0, 60.0, 22.0, 68.0, "FT3", 1, 3, 0),
        (200.0, 80.0, 212.0, 88.0, "FT3", 2, 1, 0),
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(words, page_index=10)
    assert negatives == ()
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (10.0, 60.0, 22.0, 68.0), negatives, page_index=10,
    ) is False
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (200.0, 80.0, 212.0, 88.0), negatives, page_index=10,
    ) is False


def test_column_stack_finish_codes_are_schedule_typed_negatives_not_unique_marks():
    words = (
        (10.0, 20.0, 22.0, 28.0, "FT2", 1, 1, 0),
        (10.0, 40.0, 22.0, 48.0, "FT3", 1, 2, 0),
        (10.0, 60.0, 22.0, 68.0, "FT9", 1, 3, 0),
        (200.0, 80.0, 212.0, 88.0, "FT3", 2, 1, 0),
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(words, page_index=10)
    assert {row["code"] for row in negatives} == {"FT2", "FT3", "FT9"}
    assert {row["kind"] for row in negatives} == {"schedule_column"}
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (10.0, 40.0, 22.0, 48.0), negatives, page_index=10,
    ) is True
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (200.0, 80.0, 212.0, 88.0), negatives, page_index=10,
    ) is False


def test_document_schedule_column_does_not_poison_plan_page_lone_mark():
    plan = ((200.0, 80.0, 212.0, 88.0, "FT3", 2, 1, 0),)
    schedule = (
        (10.0, 20.0, 22.0, 28.0, "FT2", 1, 1, 0),
        (10.0, 40.0, 22.0, 48.0, "FT3", 1, 2, 0),
        (10.0, 60.0, 22.0, 68.0, "FT9", 1, 3, 0),
    )
    negatives = cursor_document_schedule_or_legend_code_typed_negatives(
        {10: plan, 27: schedule},
    )
    assert negatives
    assert all(row["page_index"] == 27 for row in negatives)
    kept = cursor_exclude_schedule_or_legend_code_occurrences(
        (
            {
                "code": "FT3",
                "bbox_pdf_pts": (200.0, 80.0, 212.0, 88.0),
                "page_index": 10,
            },
            {
                "code": "FT3",
                "bbox_pdf_pts": (10.0, 40.0, 22.0, 48.0),
                "page_index": 27,
            },
        ),
        negatives,
    )
    assert len(kept) == 1
    assert kept[0]["page_index"] == 10
    assert kept[0]["code"] == "FT3"


def test_native_fitz_words_carry_page_index_and_extractor_live_field(tmp_path):
    from pb_planreader_pdf_extractor import GenericPlanReaderExtractor

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72.0, 72.0), "FT3")
    tagged = cursor_native_words_from_fitz_page(page, page_index=4)
    pdf_path = tmp_path / "blank_codes.pdf"
    doc.save(str(pdf_path))
    doc.close()
    assert tagged
    assert all(row["page_index"] == 4 for row in tagged)
    extractor = GenericPlanReaderExtractor()
    extractor.extract_from_pdf(pdf_path, pages=[0])
    live = extractor.cursor_raster_recognition_live
    assert "finish_mark_typed_negatives" in live
    assert "page_roles" in live
    assert "foreign_decoded_page_ids" in live
    assert live["measurement_authorized"] is False
    assert live["commercial_publishable"] is False


def test_max02_max03_handoff_packets_never_firm_or_mutate_canonical():
    outer = (
        (10.0, 10.0, 110.0, 10.0),
        (110.0, 10.0, 110.0, 110.0),
        (10.0, 110.0, 110.0, 110.0),
        (10.0, 10.0, 10.0, 110.0),
    )
    internals = (
        (10.0, 60.0, 110.0, 60.0),
        (10.0, 62.0, 110.0, 62.0),
        (60.0, 10.0, 60.0, 110.0),
        (62.0, 10.0, 62.0, 110.0),
    )
    furniture = (
        (30.0, 30.0, 40.0, 30.0),
        (30.0, 32.0, 40.0, 32.0),
        (30.0, 34.0, 40.0, 34.0),
    )
    receipt = compile_cursor_raster_recognition(
        (),
        source_sha256="c" * 64,
        page_index=0,
        native_vector_segments=outer + internals + furniture,
        native_vector_openings=(
            {
                "trace_opening_id": "d1",
                "kind": "hinged",
                "bounds_pdf_pts": (55.0, 8.0, 70.0, 12.0),
            },
            {
                "trace_opening_id": "w1",
                "kind": "window",
                "bounds_pdf_pts": (40.0, 108.0, 70.0, 112.0),
            },
        ),
    )
    handoff = receipt["max_canonical_handoff"]
    max02 = handoff["max02_internal_wall_evidence"]
    max03 = handoff["max03_opening_host_evidence"]
    assert max02["lane"] == "MAX02"
    assert max03["lane"] == "MAX03"
    assert max02["wall_authority"] is False
    assert max02["physical_wall_authenticated"] is False
    assert max02["measurement_authorized"] is False
    assert max02["commercial_publishable"] is False
    assert max02["mutates_canonical_walls_openings_rooms"] is False
    assert max03["host_authenticated"] is False
    assert max03["frame_authenticated"] is False
    assert max03["kind_authorized"] is False
    assert max03["measurement_authorized"] is False
    assert max03["commercial_publishable"] is False
    assert max03["opening_census"]["total"] == 2
    assert max03["opening_census"]["doors"] == 1
    assert max03["opening_census"]["windows"] == 1
    assert max03["unresolved_hosts_exposed"] is True
    assert all(
        row.get("host_authenticated") is False
        for row in max03["unresolved_opening_hosts"]
    )
    assert "CU32" in max02["statuses"]
    assert "CU51" in max03["statuses"]
    assert receipt["measurement_authorized"] is False
    sidecar = attach_cursor_raster_evidence_to_canonical_trace(
        type("T", (), {
            "model": {
                "source_sha256": "c" * 64,
                "page_index": 0,
                "trace_model_id": "tm-max",
                "walls": [],
                "openings": [],
                "rooms": [],
            },
            "trace_model_id": "tm-max",
            "source_sha256": "c" * 64,
            "page_index": 0,
            "summary": {},
        })(),
        receipt,
    )
    assert sidecar["mutates_canonical_walls_openings_rooms"] is False
    assert sidecar["max02_internal_wall_evidence"]["wall_authority"] is False
    assert sidecar["max03_opening_host_evidence"]["host_authenticated"] is False


def test_max03_unique_host_bind_and_ambiguous_host_retained_separately():
    """Unique binds list host IDs; ambiguous openings stay unresolved, never nearest."""
    from pb_cursor_raster_source_recognition_runtime import (
        _max03_opening_host_bind_census,
    )

    walls = (
        {
            "trace_wall_id": "wall-south",
            "bounds_pdf_pts": (0.0, 0.0, 200.0, 20.0),
        },
        {
            "trace_wall_id": "wall-north",
            "bounds_pdf_pts": (0.0, 180.0, 200.0, 200.0),
        },
        {
            "trace_wall_id": "wall-overlap-a",
            "bounds_pdf_pts": (40.0, 90.0, 120.0, 130.0),
        },
        {
            "trace_wall_id": "wall-overlap-b",
            "bounds_pdf_pts": (50.0, 95.0, 130.0, 140.0),
        },
    )
    openings = (
        {
            "trace_opening_id": "door-unique",
            "kind": "hinged",
            "bounds_pdf_pts": (80.0, 5.0, 100.0, 15.0),
        },
        {
            "trace_opening_id": "win-unique",
            "kind": "window",
            "bounds_pdf_pts": (60.0, 185.0, 90.0, 195.0),
        },
        {
            "trace_opening_id": "door-ambiguous",
            "kind": "hinged",
            "bounds_pdf_pts": (70.0, 100.0, 90.0, 120.0),
        },
        {
            "trace_opening_id": "door-unbound",
            "kind": "hinged",
            "bounds_pdf_pts": (300.0, 300.0, 320.0, 320.0),
        },
    )
    census = _max03_opening_host_bind_census(openings, walls)
    assert census["opening_census"]["unique_host_bound"] == 2
    assert census["opening_census"]["ambiguous"] == 1
    assert census["opening_census"]["unbound"] == 1
    binds = {
        row["trace_opening_id"]: row["trace_wall_id"]
        for row in census["unique_host_binds"]
    }
    assert binds == {"door-unique": "wall-south", "win-unique": "wall-north"}
    assert all(row["host_authenticated"] is False for row in census["unique_host_binds"])
    unresolved = {
        row["trace_opening_id"]: row["reason"]
        for row in census["unresolved_opening_hosts"]
    }
    assert unresolved["door-ambiguous"] == "ambiguous_host"
    assert unresolved["door-unbound"] == "no_host_overlap"
    amb = next(
        row for row in census["unresolved_opening_hosts"]
        if row["trace_opening_id"] == "door-ambiguous"
    )
    assert set(amb["competing_host_ids"]) == {"wall-overlap-a", "wall-overlap-b"}

    receipt = compile_cursor_raster_recognition(
        (),
        source_sha256="d" * 64,
        page_index=0,
        native_vector_segments=(
            (0.0, 10.0, 200.0, 10.0),
            (0.0, 190.0, 200.0, 190.0),
        ),
        native_vector_openings=openings,
        canonical_model={
            "source_sha256": "d" * 64,
            "page_index": 0,
            "walls": list(walls),
            "openings": list(openings),
            "rooms": [],
        },
    )
    max03 = receipt["max_canonical_handoff"]["max03_opening_host_evidence"]
    assert max03["unique_door_host_count"] == 2
    assert max03["ambiguous_door_host_count"] == 1
    assert max03["host_authenticated"] is False
    assert max03["commercial_publishable"] is False
    assert max03["unresolved_hosts_exposed"] is True
    assert {row["trace_opening_id"] for row in max03["unique_host_binds"]} == {
        "door-unique", "win-unique",
    }


def test_raw_fitz_word_tuples_recover_plan_finish_marks_not_legend_only():
    """Untagged PyMuPDF word tuples must keep plan FT marks after legend drop."""
    words = (
        (100.0, 100.0, 120.0, 112.0, "FT2", 1, 0, 0),
        (200.0, 180.0, 220.0, 192.0, "FT3", 2, 0, 0),
        (500.0, 900.0, 520.0, 912.0, "FT1", 9, 0, 0),
        (530.0, 900.0, 550.0, 912.0, "FT2", 9, 0, 1),
        (560.0, 900.0, 580.0, 912.0, "FT3", 9, 0, 2),
        (590.0, 900.0, 610.0, 912.0, "EPX", 9, 0, 3),
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(
        words, page_index=0,
    )
    assert negatives
    assert {str(row.get("kind") or "") for row in negatives} <= {
        "packed_legend_row", "schedule_line", "schedule_column",
    }
    marks = cursor_plan_sheet_material_code_occurrences(words, negatives)
    codes = {row["code"] for row in marks}
    assert "FT2" in codes
    assert "FT3" in codes
    assert all(row.get("measurement_authorized") is not True for row in marks)
    assert all(row.get("unique_plan_occurrence") is False for row in marks)
    # Legend-row glyphs themselves must stay excluded by bbox hit.
    legend_only = cursor_plan_sheet_material_code_occurrences(
        words[2:], negatives,
    )
    assert legend_only == ()


def test_extractor_vector_only_floor_plan_compiles_cu31_without_firm(tmp_path):
    from pb_planreader_pdf_extractor import GenericPlanReaderExtractor

    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((20.0, 24.0), "FLOOR PLAN")
    page.draw_rect(fitz.Rect(40.0, 40.0, 360.0, 360.0), color=(0, 0, 0), width=1.5)
    pdf_path = tmp_path / "floor_plan.pdf"
    doc.save(str(pdf_path))
    doc.close()
    extractor = GenericPlanReaderExtractor()
    extractor.extract_from_pdf(pdf_path, pages=[0])
    live = extractor.cursor_raster_recognition_live
    assert live["measurement_authorized"] is False
    assert live["commercial_publishable"] is False
    pages = tuple(row for row in (live.get("pages") or ()) if isinstance(row, dict))
    assert pages
    assert all(row.get("reason") != "no_page_raster_images" for row in pages)
    tasks = (pages[0].get("tasks") or {})
    assert "CU31" in tasks
    assert tasks["CU31"]["status"] in {"CANDIDATE", "ABSTAINED"}
    assert tasks["CU31"]["measurement_authorized"] is False
    assert all(
        (row.get("tasks") or {}).get(task_id, {}).get("status") != "FIRM"
        for row in pages
        for task_id in (row.get("tasks") or {})
    )


def test_unique_elevation_page_is_foreign_to_plan_finish_scope():
    elevation = cursor_page_role_receipt(
        page_index=3, page_type="Elevation", confidence=80, evidence="title block: north elevation",
    )
    floor = cursor_page_role_receipt(
        page_index=10, page_type="Floor Plan", confidence=80, evidence="page text: floor plan",
    )
    finishes = cursor_page_role_receipt(
        page_index=27, page_type="Finishes Schedule", confidence=70, evidence="page text: finishes schedule",
    )
    tied = cursor_page_role_receipt(
        page_index=5, page_type="Other", confidence=0, evidence="tied sheet types",
    )
    assert elevation["foreign_to_plan_finish_scope"] is True
    assert elevation["page_id"] == "4"
    assert cursor_decoded_page_is_foreign_to_plan_finish_scope(floor) is False
    assert cursor_decoded_page_is_foreign_to_plan_finish_scope(finishes) is False
    assert cursor_decoded_page_is_foreign_to_plan_finish_scope(tied) is False
    assert cursor_foreign_decoded_page_ids((elevation, floor, finishes, tied)) == ("4",)


def test_stamp_skips_hatch_white_drawing_scans_on_foreign_pages():
    class _Page:
        def __init__(self):
            self.drawing_calls = 0

        def get_text(self, kind="text"):
            return ()

        def get_drawings(self):
            self.drawing_calls += 1
            return ()

    class _Doc:
        def __init__(self, pages):
            self._pages = pages
            self.page_count = len(pages)

        def __getitem__(self, index):
            return self._pages[index]

    elevation_page = _Page()
    floor_page = _Page()
    tied_page = _Page()
    doc = _Doc((elevation_page, floor_page, tied_page))

    class _Extractor:
        cursor_raster_recognition_live = {"status": "abstained", "pages": []}

    stamp_cursor_extractor_finish_scope_live(
        _Extractor(),
        doc,
        {
            0: cursor_page_role_receipt(
                page_index=0, page_type="Elevation", confidence=80,
            ),
            1: cursor_page_role_receipt(
                page_index=1, page_type="Floor Plan", confidence=80,
            ),
            2: cursor_page_role_receipt(
                page_index=2, page_type="Other", confidence=0,
            ),
        },
    )
    assert elevation_page.drawing_calls == 0
    assert floor_page.drawing_calls >= 1
    assert tied_page.drawing_calls >= 1
    consume_params = inspect.signature(
        cursor_open_plan_section_consume_from_claim
    ).parameters
    assert tuple(consume_params) == (
        "claim",
        "canonical_floor_id",
        "proposed_room_label",
        "corroborated_figured_area_m2",
    )


def test_page_roles_from_native_words_use_existing_sheet_type_not_filename():
    roles = cursor_page_roles_from_native_words(
        {
            0: (
                (10.0, 10.0, 80.0, 20.0, "NORTH", 1, 1, 0),
                (90.0, 10.0, 160.0, 20.0, "ELEVATION", 1, 1, 1),
            ),
            1: (
                (10.0, 10.0, 80.0, 20.0, "FLOOR", 1, 1, 0),
                (90.0, 10.0, 140.0, 20.0, "PLAN", 1, 1, 1),
            ),
        }
    )
    by_index = {row["page_index"]: row for row in roles}
    assert by_index[0]["page_type"] == "Elevation"
    assert by_index[0]["foreign_to_plan_finish_scope"] is True
    assert by_index[1]["page_type"] == "Floor Plan"
    assert by_index[1]["foreign_to_plan_finish_scope"] is False
    assert by_index[1]["measurement_authorized"] is False


def test_one_based_decoded_page_keys_match_ag_material_publish_contract():
    roles = cursor_page_roles_from_native_words(
        {
            1: (
                (10.0, 10.0, 80.0, 20.0, "NORTH", 1, 1, 0),
                (90.0, 10.0, 160.0, 20.0, "ELEVATION", 1, 1, 1),
            ),
            2: (
                (10.0, 10.0, 80.0, 20.0, "FLOOR", 1, 1, 0),
                (90.0, 10.0, 140.0, 20.0, "PLAN", 1, 1, 1),
            ),
        }
    )
    by_id = {row["page_id"]: row for row in roles}
    assert by_id["1"]["page_index"] == 0
    assert by_id["1"]["page_type"] == "Elevation"
    assert by_id["1"]["foreign_to_plan_finish_scope"] is True
    assert by_id["2"]["page_type"] == "Floor Plan"
    assert by_id["2"]["foreign_to_plan_finish_scope"] is False
    kept = cursor_decoded_pages_for_plan_finish_scope((1, 2), roles)
    assert kept == (2,)
    assert cursor_foreign_decoded_page_ids(roles) == ("1",)


def test_ag_publish_snippet_uses_one_based_fitz_words_and_skips_elevation():
    doc = fitz.open()
    floor = doc.new_page()
    floor.insert_text((72.0, 72.0), "GENERAL ARRANGEMENT FLOOR PLAN")
    elevation = doc.new_page()
    elevation.insert_text((72.0, 72.0), "NORTH ELEVATION")
    scoped_pages = (1, 2)
    native_words_by_page = {
        pno: cursor_native_words_from_fitz_page(
            doc.load_page(pno - 1), page_index=pno,
        )
        for pno in scoped_pages
    }
    roles = cursor_page_roles_from_native_words(native_words_by_page)
    kept = cursor_decoded_pages_for_plan_finish_scope(scoped_pages, roles)
    foreign = cursor_foreign_decoded_page_ids(roles)
    doc.close()
    assert "2" in foreign
    assert 2 not in kept
    assert 1 in kept


def test_title_block_sheet_type_outranks_native_word_join():
    elevation = cursor_page_role_from_title_or_native_text(
        page_index=2,
        title="NORTH ELEVATION",
        title_confidence=80,
        native_text="FLOOR PLAN",
    )
    floor = cursor_page_role_from_title_or_native_text(
        page_index=6,
        title="GENERAL ARRANGEMENT FLOOR PLAN",
        title_confidence=80,
        native_text="",
    )
    unknown = cursor_page_role_from_title_or_native_text(
        page_index=0,
        title="",
        title_confidence=0,
        native_text="",
    )
    assert elevation["page_type"] == "Elevation"
    assert elevation["foreign_to_plan_finish_scope"] is True
    assert floor["page_type"] == "Floor Plan"
    assert floor["foreign_to_plan_finish_scope"] is False
    assert unknown["unique"] is False
    assert unknown["foreign_to_plan_finish_scope"] is False


def test_decoded_pages_drop_in_skips_unique_foreign_sheets_only():
    elevation = cursor_page_role_receipt(
        page_index=3, page_type="Elevation", confidence=80,
    )
    floor = cursor_page_role_receipt(
        page_index=10, page_type="Floor Plan", confidence=80,
    )
    tied = cursor_page_role_receipt(
        page_index=5, page_type="Other", confidence=0,
    )
    kept = cursor_decoded_pages_for_plan_finish_scope(
        (4, 11, 6, 11),
        (elevation, floor, tied),
    )
    assert kept == (6, 11)
    assert cursor_decoded_pages_for_plan_finish_scope((4, 11), ()) == (4, 11)


def test_occurrence_results_drop_foreign_pages_and_schedule_columns():
    schedule = (
        (10.0, 20.0, 22.0, 28.0, "FT2", 1, 1, 0),
        (10.0, 40.0, 22.0, 48.0, "FT3", 1, 2, 0),
        (10.0, 60.0, 22.0, 68.0, "FT9", 1, 3, 0),
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(schedule, page_index=27)
    results = (
        {
            "records": (
                {
                    "page_id": "11",
                    "bbox_pdf_pts": (200.0, 80.0, 212.0, 88.0),
                    "code": "FT3",
                },
                {
                    "page_id": "4",
                    "bbox_pdf_pts": (10.0, 10.0, 20.0, 20.0),
                    "code": "FT3",
                },
                {
                    "page_id": "28",
                    "bbox_pdf_pts": (10.0, 40.0, 22.0, 48.0),
                    "code": "FT3",
                },
            )
        },
    )
    filtered = cursor_filter_material_occurrence_results(
        results,
        foreign_page_ids=("4",),
        schedule_or_legend_negatives=negatives,
    )
    kept = filtered[0]["records"]
    assert len(kept) == 1
    assert kept[0]["page_id"] == "11"
    assert kept[0]["code"] == "FT3"


def test_fitz_document_drop_in_skips_unique_elevation_keeps_unknown_and_finish_sheet():
    doc = fitz.open()
    floor = doc.new_page()
    floor.insert_text((72.0, 72.0), "GENERAL ARRANGEMENT FLOOR PLAN")
    floor.insert_text((200.0, 200.0), "FT3")
    elevation = doc.new_page()
    elevation.insert_text((72.0, 72.0), "NORTH ELEVATION")
    elevation.insert_text((200.0, 200.0), "FT3 CARPET ON CONCRETE")
    notes = doc.new_page()
    notes.insert_text((72.0, 72.0), "GENERAL NOTES")
    roles = cursor_page_roles_from_fitz_document(doc, decoded_pages=(1, 2, 3))
    by_id = {row["page_id"]: row for row in roles}
    assert by_id["2"]["page_type"] == "Elevation"
    assert by_id["2"]["foreign_to_plan_finish_scope"] is True
    assert by_id["1"]["foreign_to_plan_finish_scope"] is False
    assert by_id["3"]["foreign_to_plan_finish_scope"] is False
    kept = cursor_decoded_pages_for_plan_finish_scope_from_fitz(doc, (1, 2, 3))
    assert kept == (1, 3)
    assert cursor_decoded_pages_for_plan_finish_scope_from_fitz(doc, (1, 2)) == (1,)
    doc.close()


def test_packed_same_y_cad_legend_codes_are_typed_negatives_spaced_rooms_are_not():
    legend = (
        {
            "bbox": (10.0, 20.0, 22.0, 28.0),
            "text": "FT1",
            "page_index": 10,
            "block_no": 1,
            "line_no": 0,
        },
        {
            "bbox": (30.0, 20.4, 42.0, 28.4),
            "text": "FT2",
            "page_index": 10,
            "block_no": 2,
            "line_no": 0,
        },
        {
            "bbox": (50.0, 20.8, 62.0, 28.8),
            "text": "FT3",
            "page_index": 10,
            "block_no": 3,
            "line_no": 0,
        },
        {
            "bbox": (200.0, 80.0, 212.0, 88.0),
            "text": "FT3",
            "page_index": 10,
            "block_no": 4,
            "line_no": 0,
        },
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(legend, page_index=10)
    assert {row["code"] for row in negatives} == {"FT1", "FT2", "FT3"}
    assert {row["kind"] for row in negatives} == {"packed_legend_row"}
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (50.0, 20.0, 62.0, 28.0), negatives, page_index=10,
    ) is True
    assert bbox_hits_cursor_schedule_or_legend_code_negative(
        (200.0, 80.0, 212.0, 88.0), negatives, page_index=10,
    ) is False
    rooms = (
        {
            "bbox": (10.0, 20.0, 22.0, 28.0),
            "text": "FT3",
            "page_index": 10,
            "block_no": 1,
            "line_no": 0,
        },
        {
            "bbox": (100.0, 20.0, 112.0, 28.0),
            "text": "FT3",
            "page_index": 10,
            "block_no": 2,
            "line_no": 0,
        },
        {
            "bbox": (190.0, 20.0, 202.0, 28.0),
            "text": "FT3",
            "page_index": 10,
            "block_no": 3,
            "line_no": 0,
        },
    )
    assert cursor_schedule_or_legend_code_typed_negatives(rooms, page_index=10) == ()
    pair = (
        {
            "bbox": (10.0, 20.0, 22.0, 28.0),
            "text": "FT2",
            "page_index": 10,
            "block_no": 1,
            "line_no": 0,
        },
        {
            "bbox": (30.0, 20.0, 42.0, 28.0),
            "text": "FT3",
            "page_index": 10,
            "block_no": 2,
            "line_no": 0,
        },
    )
    assert cursor_schedule_or_legend_code_typed_negatives(pair, page_index=10) == ()


def test_packed_legend_kind_does_not_drop_schedule_column_definition_candidates():
    legend = (
        {
            "bbox": (10.0, 20.0, 22.0, 28.0),
            "text": "FT1",
            "page_index": 10,
            "block_no": 1,
            "line_no": 0,
        },
        {
            "bbox": (30.0, 20.4, 42.0, 28.4),
            "text": "FT2",
            "page_index": 10,
            "block_no": 2,
            "line_no": 0,
        },
        {
            "bbox": (50.0, 20.8, 62.0, 28.8),
            "text": "FT3",
            "page_index": 10,
            "block_no": 3,
            "line_no": 0,
        },
    )
    negatives = cursor_schedule_or_legend_code_typed_negatives(legend, page_index=10)
    legend_hit = (
        "part",
        3,
        ({"text": "FT3", "bbox": (50.0, 20.8, 62.0, 28.8), "page_index": 10},),
        "FT3",
        {"description": ""},
    )
    schedule_row = (
        "part",
        8,
        (
            {"text": "FT3", "bbox": (10.0, 200.0, 22.0, 208.0), "page_index": 10},
            {"text": "VINYL", "bbox": (30.0, 200.0, 80.0, 208.0), "page_index": 10},
        ),
        "FT3",
        {"description": "VINYL SHEETING"},
    )
    kept = cursor_exclude_packed_legend_material_candidates(
        (legend_hit, schedule_row), negatives,
    )
    assert len(kept) == 1
    assert kept[0][1] == 8
    assert kept[0][3] == "FT3"
    column_with_legend_glyph = (
        "part",
        262,
        (
            {"text": "AMBER", "bbox": (1376.0, 1210.0, 1390.0, 1224.0), "page_index": 10},
            {"text": "FT3", "bbox": (50.0, 20.8, 62.0, 28.8), "page_index": 10},
        ),
        "FT3",
        {"description": "AMBER TILES"},
    )
    kept_column = cursor_exclude_packed_legend_material_candidates(
        (legend_hit, column_with_legend_glyph), negatives,
    )
    assert len(kept_column) == 1
    assert kept_column[0][1] == 262


def test_untrusted_typography_tokens_do_not_block_recovered_schedule_row():
    assert cursor_schedule_untrusted_token_is_typography_only("-") is True
    assert cursor_schedule_untrusted_token_is_typography_only("600x600") is True
    assert cursor_schedule_untrusted_token_is_typography_only("“DURA") is True
    assert cursor_schedule_untrusted_token_is_typography_only("GREY”") is True
    assert cursor_schedule_untrusted_token_is_typography_only("WHITE’.") is True
    assert cursor_schedule_untrusted_token_is_typography_only("‘STOCKTON") is True
    assert cursor_schedule_untrusted_token_is_typography_only("VINYL") is False
    assert cursor_schedule_untrusted_token_is_typography_only("FT3") is False
    words = (
        {"text": "FT3", "trusted": True},
        {"text": "AMBER", "trusted": True},
        {"text": "TILES", "trusted": True},
        {"text": "-", "trusted": False},
        {"text": "600x600", "trusted": False},
        {"text": "“DURA", "trusted": False},
        {"text": "GREY”", "trusted": False},
    )
    assert cursor_recovered_schedule_block_untrusted_is_typography_only(words) is True
    assert cursor_admit_recovered_schedule_block(words) is True
    assert cursor_admit_recovered_schedule_block(()) is False
    ft2 = (
        {"text": "FT2", "trusted": True},
        {"text": "TILE", "trusted": True},
        {"text": "–", "trusted": False},
        {"text": "800x400", "trusted": False},
        {"text": "‘STOCKTON", "trusted": False},
        {"text": "WHITE’.", "trusted": False},
    )
    assert cursor_recovered_schedule_block_untrusted_is_typography_only(ft2) is True
    assert cursor_admit_recovered_schedule_block(ft2) is True
    blocked = (
        {"text": "FT3", "trusted": True},
        {"text": "AMBER", "trusted": True},
        {"text": "VINYL", "trusted": False},
    )
    assert cursor_recovered_schedule_block_untrusted_is_typography_only(blocked) is False
    assert cursor_admit_recovered_schedule_block(blocked) is False
    assert cursor_recovered_schedule_block_untrusted_is_typography_only(
        ({"text": "FT3", "trusted": True},)
    ) is False
    assert cursor_admit_recovered_schedule_block(({"text": "FT3", "trusted": True},)) is True


def test_plan_sheet_occurrences_keep_cad_split_codes_and_do_not_invent_pairs():
    legend = {
        "kind": "packed_legend_row",
        "page_index": 11,
        "bbox_pdf_pts": (1370.0, 2190.0, 1400.0, 2220.0),
        "code": "FT3",
    }
    words = (
        {"text": "FOOD", "block_no": 106, "page_index": 11, "bbox": (443.0, 668.0, 461.0, 698.0)},
        {"text": "PREP", "block_no": 106, "page_index": 11, "bbox": (443.0, 632.0, 461.0, 662.0)},
        {"text": "FT3", "block_no": 112, "page_index": 11, "bbox": (309.0, 615.0, 322.0, 630.0)},
        {"text": "FT3", "block_no": 114, "page_index": 11, "bbox": (730.0, 500.0, 743.0, 515.0)},
        {"text": "FT3", "block_no": 262, "page_index": 11, "bbox": (1376.0, 2197.0, 1390.0, 2213.0)},
        {"text": "FT3", "block_no": 50, "page_index": 11, "bbox": (10.0, 10.0, 20.0, 20.0)},
    )
    same_block_words = words + (
        {"text": "FT3", "block_no": 106, "page_index": 11, "bbox": (443.0, 600.0, 456.0, 616.0)},
    )
    kept = cursor_plan_sheet_material_code_occurrences(words, (legend,))
    assert [row["block_no"] for row in kept] == [112, 114, 50]
    assert all(row["unique_plan_occurrence"] is False for row in kept)
    assert kept[0]["x"] == (309.0 + 322.0) / 2.0
    assert kept[0]["y"] == (615.0 + 630.0) / 2.0
    assert cursor_same_native_block_room_label_and_code_pairs(
        words, (legend,), room_label_tokens=("FOOD", "PREP"),
    ) == ()
    pairs = cursor_same_native_block_room_label_and_code_pairs(
        same_block_words, (legend,), room_label_tokens=("FOOD", "PREP"),
    )
    assert {row["label"] for row in pairs} == {"FOOD", "PREP"}
    assert {row["code"] for row in pairs} == {"FT3"}
    assert all(row["block_no"] == 106 and row["unique_pair"] is False for row in pairs)


def test_plan_sheet_finish_marks_are_generic_and_drop_legend_glyphs():
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), "FT9")
    page.insert_text((20, 80), "EPX")
    page.insert_text((20, 120), "WA12")
    page.insert_text((150, 180), "FT9")
    page.insert_text((165, 180), "EPX")
    page.insert_text((180, 180), "WA12")
    marks = cursor_extract_plan_sheet_finish_marks(page, page_index=0)
    codes = sorted({row["code"] for row in marks})
    assert "FT9" in codes
    assert "EPX" in codes
    assert "WA12" in codes
    assert all(row["unique_plan_occurrence"] is False for row in marks)
    legend_hits = [
        row for row in marks
        if row["y"] is not None and row["y"] >= 170
    ]
    assert legend_hits == []
    doc.close()


def test_extractor_live_stamps_plan_sheet_marks_without_unique_winner():
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), "FT9")
    page.insert_text((20, 80), "WA12")

    class _Extractor:
        cursor_raster_recognition_live = {"status": "abstained", "pages": []}

    extractor = _Extractor()
    stamp_cursor_extractor_finish_scope_live(extractor, doc, {})
    live = extractor.cursor_raster_recognition_live
    codes = sorted({row["code"] for row in live.get("plan_sheet_finish_marks") or ()})
    assert "FT9" in codes
    assert "WA12" in codes
    assert live.get("plan_sheet_finish_unique") is False
    counts = live.get("plan_sheet_finish_code_counts") or {}
    assert counts.get("unique_plan_occurrence") is False
    assert counts.get("pick_winner") is False
    assert live.get("use_section_label_as_floor_polygon_target") is False
    assert live.get("section_label_is_not_exclusive_room") is True
    assert live.get("unique_floor_mark_bind_allowed") is False
    assert live.get("min_parent_cover") == 0.95
    assert live.get("min_box_cover") == 0.15
    assert live.get("skip_half_cover_unique_bind") is True
    assert live.get("section_boundary_ambiguous") is True
    assert live.get("independent_section_quantity_allowed") is False
    assert live.get("title_strip_room_names") == []
    assert isinstance(live.get("label_rows"), list)
    assert live.get("measurement_authorized") is False
    packet = cursor_finish_scope_packet_from_extractor(extractor)
    assert packet["unique_floor_mark_bind_allowed"] is False
    assert packet["tgt_in_floor_unique_bind_forbidden"] is True
    assert packet["target_box_used_as_room_polygon"] is False
    assert packet["use_floor_in_tgt_only"] is True
    assert packet["min_parent_cover"] == 0.95
    assert packet["min_box_cover"] == 0.15
    assert packet["skip_half_cover_unique_bind"] is True
    assert isinstance(packet.get("label_rows"), list)
    assert packet["section_boundary_ambiguous"] is True
    assert packet["independent_section_quantity_allowed"] is False
    assert packet["mutates_canonical_walls_openings_rooms"] is False
    doc.close()


def test_finish_scope_packet_merges_title_strip_names_from_live_and_sidecar():
    class _Extractor:
        cursor_raster_recognition_live = {
            "title_strip_room_names": ["DRY STORE"],
            "page_roles": [],
        }
        cursor_raster_canonical_handoff_live = {
            "sidecars": [
                {"open_plan_section_evidence": {"title_strip_room_names": ["COLD ROOM", "DRY STORE"]}},
            ],
        }

    packet = cursor_finish_scope_packet_from_extractor(_Extractor())
    assert packet["title_strip_room_names"] == ["COLD ROOM", "DRY STORE"]
    assert packet["unique_floor_mark_bind_allowed"] is False
    assert "OFFICE" not in packet["title_strip_room_names"]


def test_extractor_live_stamps_caller_extra_codes_without_unique_winner():
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), "ZZQ")
    page.insert_text((20, 80), "ZZQ")

    class _Extractor:
        cursor_raster_recognition_live = {"status": "abstained", "pages": []}

    extractor = _Extractor()
    stamp_cursor_extractor_finish_scope_live(extractor, doc, {}, extra_codes=("ZZQ",))
    live = extractor.cursor_raster_recognition_live
    codes = [row["code"] for row in live.get("plan_sheet_finish_marks") or ()]
    assert codes.count("ZZQ") == 2
    counts = live.get("plan_sheet_finish_code_counts") or {}
    assert counts.get("counts", {}).get("ZZQ") == 2
    assert "ZZQ" in (counts.get("competing_codes") or ())
    assert counts.get("unique_floor_mark_bind_allowed") is False
    assert live.get("plan_sheet_finish_unique") is False
    assert live.get("extra_codes") == ["ZZQ"]
    receipt = compile_cursor_raster_recognition(
        _box_faces(),
        source_sha256="c" * 64,
        page_index=0,
        source_words=(
            {"text": "ZZQ", "bbox": (20.0, 36.0, 40.0, 48.0), "page_index": 0},
            {"text": "ZZQ", "bbox": (20.0, 76.0, 40.0, 88.0), "page_index": 0},
        ),
        extra_codes=("ZZQ",),
    )
    codes = [
        row["code"]
        for row in receipt["max_canonical_handoff"]["open_plan_section_evidence"]["plan_sheet_finish_marks"]
    ]
    assert codes.count("ZZQ") == 2
    assert receipt["max_canonical_handoff"]["open_plan_section_evidence"]["unique_floor_mark_bind_allowed"] is False
    doc.close()


def test_open_plan_section_receipts_do_not_invent_partition_walls():
    words = (
        {"text": "ZONEA", "block_no": 1, "page_index": 2, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "block_no": 2, "page_index": 2, "bbox": (80.0, 10.0, 90.0, 20.0)},
        {"text": "FT9", "block_no": 3, "page_index": 2, "bbox": (12.0, 40.0, 22.0, 50.0)},
        {"text": "FT8", "block_no": 4, "page_index": 2, "bbox": (200.0, 200.0, 210.0, 210.0)},
    )
    labels = cursor_open_plan_section_label_receipts(
        words, section_label_tokens=("ZONEA", "ZONEB"),
    )
    assert {row["text"] for row in labels} == {"ZONEA", "ZONEB"}
    assert all(row["implies_partition_wall"] is False for row in labels)
    assert all(row["splits_parent_room"] is False for row in labels)
    marks = cursor_plan_sheet_material_code_occurrences(words, ())
    inside = cursor_finish_marks_inside_box(marks, (0.0, 0.0, 100.0, 100.0))
    assert [row["code"] for row in inside] == ["FT9"]
    receipt = cursor_section_vs_parent_room_receipt(
        section_labels=labels,
        parent_room_box=(0.0, 0.0, 100.0, 100.0),
        finish_marks=marks,
        raster_gaps=((40.0, 10.0, 40.0, 50.0),),
    )
    assert receipt["implies_partition_wall"] is False
    assert receipt["splits_parent_room"] is False
    assert receipt["section_polygon_invented"] is False
    assert receipt["unique_section_finish"] is False
    assert receipt["distinct_finish_codes_in_parent"] == ["FT9"]
    assert receipt["section_transition_gaps_pdf_pts"] == [[40.0, 10.0, 40.0, 50.0]]
    assert receipt["false_internal_wall_assumption_faces"] == []
    assert receipt["registration_status"] is None


def test_unpaired_face_between_section_labels_is_false_internal_wall_assumption():
    labels = (
        {"text": "ZONEA", "page_index": 2, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "page_index": 2, "bbox": (80.0, 10.0, 90.0, 20.0)},
    )
    unpaired = ((40.0, 8.0, 42.0, 22.0),)
    paired = ((40.0, 8.0, 42.0, 22.0),)
    assumed = cursor_false_internal_wall_assumption_faces(unpaired, labels)
    assert len(assumed) == 1
    assert assumed[0]["false_internal_wall_assumption"] is True
    assert assumed[0]["wall_authority"] is False
    assert assumed[0]["implies_partition_wall"] is False
    assert cursor_false_internal_wall_assumption_faces(
        unpaired, labels, paired_faces=paired,
    ) == ()
    assert cursor_false_internal_wall_assumption_faces(
        unpaired, labels[:1],
    ) == ()


def test_multiword_section_phrases_require_the_same_native_block():
    words = (
        {"text": "FOOD", "block_no": 106, "page_index": 11, "bbox": (40.0, 60.0, 50.0, 70.0)},
        {"text": "PREP", "block_no": 106, "page_index": 11, "bbox": (40.0, 40.0, 50.0, 50.0)},
        {"text": "FOOD", "block_no": 105, "page_index": 11, "bbox": (80.0, 60.0, 90.0, 70.0)},
        {"text": "UP", "block_no": 22, "page_index": 7, "bbox": (10.0, 10.0, 15.0, 15.0)},
        {"text": "WASH", "block_no": 168, "page_index": 7, "bbox": (20.0, 20.0, 30.0, 30.0)},
        {"text": "UP", "block_no": 168, "page_index": 7, "bbox": (20.0, 32.0, 30.0, 42.0)},
    )
    labels = cursor_open_plan_section_label_receipts(
        words, section_label_tokens=("FOOD PREP", "WASH UP"),
    )
    texts = {(row["text"], row["block_no"], row["page_index"]) for row in labels}
    assert ("FOOD PREP", 106, 11) in texts
    assert ("WASH UP", 168, 7) in texts
    assert all(row[0] != "FOOD" for row in texts)
    assert all(not (row[0] == "WASH UP" and row[1] == 22) for row in texts)
    assert all(row["implies_partition_wall"] is False for row in labels)


def test_hatch_regions_and_registration_handoff_are_not_section_authority():
    inside = cursor_hatch_regions_inside_parent_box(
        ((10.0, 10.0, 30.0, 30.0), (200.0, 200.0, 210.0, 210.0)),
        (0.0, 0.0, 100.0, 100.0),
    )
    assert len(inside) == 1
    assert inside[0]["section_transition"] is True
    assert inside[0]["unique_section_finish"] is False
    assert inside[0]["section_polygon_invented"] is False
    blocked = cursor_section_registration_handoff(
        dpi=144,
        source_image_sha256="not-a-hash",
        support_page_index=11,
        target_page_index=7,
    )
    assert blocked["registration"]["status"] == "ABSTAINED"
    assert blocked["mutates_canonical_walls_openings_rooms"] is False
    ok = cursor_section_registration_handoff(
        dpi=144,
        source_image_sha256="b" * 64,
        matrix_abcd=(2.0, 0.0, 0.0, 2.0),
        support_page_index=11,
        target_page_index=7,
    )
    assert ok["registration"]["status"] == "CANDIDATE"
    assert ok["measurement_authorized"] is False
    assert ok["section_polygon_invented"] is False


def test_hatch_ticks_require_repeating_unfilled_rects_and_white_fills_are_not_hatches():
    doc = fitz.open()
    page = doc.new_page(width=80, height=80)
    for x, y in ((10.0, 10.0), (16.0, 10.0), (10.0, 16.0), (16.0, 16.0)):
        page.draw_rect(
            fitz.Rect(x, y, x + 4.0, y + 4.0),
            color=(0.0, 0.0, 0.0),
            fill=None,
            width=0.4,
        )
    page.draw_rect(fitz.Rect(2.0, 2.0, 7.0, 4.0), color=(0.0, 0.0, 0.0), fill=None, width=0.4)
    page.draw_rect(
        fitz.Rect(50.0, 50.0, 70.0, 70.0),
        color=(0.0, 0.0, 0.0),
        fill=(1.0, 1.0, 1.0),
    )
    ticks = cursor_extract_plan_sheet_hatch_tick_regions(page, page_index=0)
    assert len(ticks) == 4
    assert all(row["hatch_tick"] is True for row in ticks)
    assert all(row["unique_section_finish"] is False for row in ticks)
    assert all(row["section_polygon_invented"] is False for row in ticks)
    whites = cursor_white_background_fill_receipts(page, page_index=0)
    assert len(whites) >= 1
    assert all(row["white_background_fill"] is True for row in whites)
    assert all(row["wall_authority"] is False for row in whites)
    parent = ((8.0, 8.0), (22.0, 8.0), (22.0, 22.0), (8.0, 22.0))
    inside_parent = cursor_hatch_ticks_inside_parent_polygon(
        page, parent, page_index=0,
    )
    assert len(inside_parent) == 4
    capped_parent = cursor_hatch_ticks_inside_parent_polygon(
        page, parent, page_index=0, max_rows=4,
    )
    assert 1 <= len(capped_parent) <= 4
    assert cursor_hatch_ticks_inside_parent_polygon(
        page, parent, page_index=0, max_rows=0,
    ) == ()
    far = ((50.0, 50.0), (70.0, 50.0), (70.0, 70.0), (50.0, 70.0))
    assert cursor_hatch_ticks_inside_parent_polygon(page, far, page_index=0) == ()
    payload = doc.tobytes()
    doc.close()
    packet = cursor_finish_scope_packet_from_pdf_bytes(payload)
    assert packet["unique_floor_mark_bind_allowed"] is False
    assert packet["independent_section_quantity_allowed"] is False
    assert any(row.get("hatch_tick") for row in packet.get("hatch_tick_regions") or ())
    assert any(row.get("white_background_fill") for row in packet.get("white_background_fill_receipts") or ())
    white_gate = cursor_white_fill_is_not_wall_or_room(
        white_background_fill_receipts=whites,
        target_box_pdf_pts=(50.0, 50.0, 70.0, 70.0),
    )
    assert white_gate["white_fill_is_wall"] is False
    assert white_gate["white_fill_is_hatch"] is False
    assert white_gate["white_fill_used_as_room_polygon"] is False
    assert white_gate["skip_unique_bind"] is False
    assert white_gate["unique_floor_mark_bind_allowed"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        white_background_fill_receipts=whites,
        candidate_count=1,
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["white_fill_is_wall"] is False
    assert exclusive["white_fill_used_as_room_polygon"] is False


def test_white_fill_and_hatch_extractors_honor_max_rows_and_stamp_safety_bound():
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    for i in range(20):
        x = 8.0 + (i % 10) * 8.0
        y = 8.0 + (i // 10) * 8.0
        page.draw_rect(
            fitz.Rect(x, y, x + 4.0, y + 4.0),
            color=(0.0, 0.0, 0.0),
            fill=None,
            width=0.4,
        )
        page.draw_rect(
            fitz.Rect(200.0 + i, 200.0 + i, 210.0 + i, 210.0 + i),
            color=(0.0, 0.0, 0.0),
            fill=(1.0, 1.0, 1.0),
        )
    whites = cursor_white_background_fill_receipts(page, page_index=0, max_rows=3)
    assert len(whites) == 3
    ticks = cursor_extract_plan_sheet_hatch_tick_regions(
        page, page_index=0, max_rows=3,
    )
    assert 1 <= len(ticks) <= 3
    empty = cursor_white_background_fill_receipts(page, page_index=0, max_rows=0)
    assert empty == ()
    capped = cursor_extract_plan_sheet_hatch_tick_regions(
        page, page_index=0, max_rows=4,
    )
    assert 1 <= len(capped) <= 4
    assert cursor_extract_plan_sheet_hatch_tick_regions(
        page, page_index=0, max_rows=0,
    ) == ()
    consume_params = inspect.signature(
        cursor_open_plan_section_consume_from_claim
    ).parameters
    assert tuple(consume_params) == (
        "claim",
        "canonical_floor_id",
        "proposed_room_label",
        "corroborated_figured_area_m2",
    )
    doc.close()

    bound = fitz.open()
    for _ in range(3):
        sheet = bound.new_page(width=80, height=80)
        for i in range(200):
            sheet.draw_rect(
                fitz.Rect(1.0 + (i % 20), 1.0 + (i // 20), 6.0 + (i % 20), 4.0 + (i // 20)),
                color=(0.0, 0.0, 0.0),
                fill=(1.0, 1.0, 1.0),
            )

    class _Extractor:
        cursor_raster_recognition_live = {"status": "abstained", "pages": []}

    extractor = _Extractor()
    stamp_cursor_extractor_finish_scope_live(extractor, bound, {})
    live = extractor.cursor_raster_recognition_live
    assert live.get("white_background_fill_receipts") == []
    assert live.get("white_background_fill_exceed_safety_bound") is True
    assert live.get("unique_floor_mark_bind_allowed") is False
    assert live.get("measurement_authorized") is False
    assert live.get("commercial_publishable") is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        white_background_fill_receipts=live.get("white_background_fill_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    bound.close()
    labels = (
        {"text": "FOOD PREP", "bbox": (10.0, 8.0, 14.0, 12.0)},
        {"text": "WASH UP", "bbox": (16.0, 8.0, 20.0, 12.0)},
    )
    boundary = cursor_open_plan_section_boundary_receipt(
        section_labels=labels,
        finish_marks=({"code": "FT3", "x": 12.0, "y": 12.0}, {"code": "FT3", "x": 18.0, "y": 12.0}),
        hatch_regions=ticks,
        parent_room_box=(8.0, 8.0, 22.0, 22.0),
    )
    assert boundary["exclusive_hatch_for_one_section"] is False
    assert boundary["independent_section_quantity_allowed"] is False


def test_section_label_is_not_exclusive_room_and_office_is_left_alone():
    labels = (
        {"text": "ZONEA", "page_index": 2, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "page_index": 2, "bbox": (80.0, 40.0, 90.0, 50.0)},
    )
    section = cursor_section_label_is_not_exclusive_room("ZONEA", labels)
    assert section["matched_open_plan_section"] is True
    assert section["exclusive_physical_room"] is False
    assert section["use_as_floor_polygon_target"] is False
    assert section["skip_wall_bounded_unique_mark_registrar"] is True
    assert section["require_unique_plan_mark"] is False
    assert section["unique_floor_mark_bind_allowed"] is False
    assert section["retain_parent_room_identity"] is True
    assert section["section_polygon_invented"] is False
    office = cursor_section_label_is_not_exclusive_room("OFFICE", labels)
    assert office["matched_open_plan_section"] is False
    assert office["exclusive_physical_room"] is None
    assert office["use_as_floor_polygon_target"] is None
    assert office["skip_wall_bounded_unique_mark_registrar"] is None
    parent = cursor_parent_box_from_open_plan_section_labels(labels)
    assert parent["pages"][0]["parent_room_box"] == [10.0, 10.0, 90.0, 50.0]
    assert parent["parent_box_is_wall"] is False
    assert parent["section_polygon_invented"] is False


def test_extra_schedule_codes_are_not_a_named_plan_allowlist():
    words = (
        {"text": "ZZQ", "block_no": 1, "page_index": 2, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZZQ", "block_no": 2, "page_index": 2, "bbox": (40.0, 40.0, 50.0, 50.0)},
        {"text": "FT9", "block_no": 3, "page_index": 2, "bbox": (70.0, 70.0, 80.0, 80.0)},
    )
    none = cursor_plan_sheet_material_code_occurrences(words, ())
    assert [row["code"] for row in none] == ["FT9"]
    extra = cursor_plan_sheet_material_code_occurrences(
        words, (), extra_codes=("ZZQ",),
    )
    counts = cursor_plan_sheet_finish_code_counts(extra)
    assert counts["counts"]["ZZQ"] == 2
    assert counts["counts"]["FT9"] == 1
    assert "ZZQ" in counts["competing_codes"]
    assert counts["unique_floor_mark_bind_allowed"] is False
    assert all(row["unique_plan_occurrence"] is False for row in extra)


def test_registrar_dropin_accepts_one_arg_fitz_page_and_extra_codes():
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), "FT9")
    page.insert_text((20, 80), "ZZQ")
    page.insert_text((80, 140), "ZZQ")
    one_arg = cursor_plan_sheet_finish_marks_for_registrar(page)
    assert [row["code"] for row in one_arg] == ["FT9"]
    assert all(row["registered_region"] is False for row in one_arg)
    extra = cursor_plan_sheet_finish_marks_for_registrar(page, extra_codes=("ZZQ",))
    codes = [row["code"] for row in extra]
    assert codes.count("FT9") == 1
    assert codes.count("ZZQ") == 2
    assert all(row["registered_region"] is False for row in extra)
    doc.close()


def test_skip_unique_mark_registrar_for_open_plan_section_even_with_one_mark():
    marks = ({"code": "FT9", "x": 20.0, "y": 20.0},)
    food = cursor_skip_unique_floor_mark_registrar_for_support_box(
        proposed_room_label="FOOD PREP",
        section_label_tokens=("FOOD PREP", "WASH UP", "DRY STORE"),
        marks=marks,
        box=(10.0, 10.0, 40.0, 40.0),
    )
    assert food["skip_wall_bounded_unique_mark_registrar"] is True
    assert food["unique_floor_mark_bind_allowed"] is False
    assert food["matched_section_token"] is True
    office = cursor_skip_unique_floor_mark_registrar_for_support_box(
        proposed_room_label="OFFICE",
        section_label_tokens=("FOOD PREP", "WASH UP", "DRY STORE"),
        marks=marks,
        box=(10.0, 10.0, 40.0, 40.0),
    )
    assert office["matched_section_token"] is False
    assert office["skip_wall_bounded_unique_mark_registrar"] is False
    assert office["unique_floor_mark_bind_allowed"] is False
    competing = cursor_skip_unique_floor_mark_registrar_for_support_box(
        proposed_room_label="OFFICE",
        section_label_tokens=("FOOD PREP",),
        marks=(
            {"code": "FT9", "x": 20.0, "y": 20.0},
            {"code": "FT9", "x": 30.0, "y": 30.0},
        ),
        box=(10.0, 10.0, 40.0, 40.0),
    )
    assert competing["skip_wall_bounded_unique_mark_registrar"] is True
    assert competing["competing_codes"] == ["FT9"]


def test_cross_view_section_skips_unique_bind_even_with_one_candidate():
    food = cursor_open_plan_section_cross_view_bind(
        proposed_room_label="FOOD PREP",
        section_label_tokens=("FOOD PREP", "WASH UP", "DRY STORE"),
        candidate_count=1,
    )
    assert food["skip_unique_cross_view_bind"] is True
    assert food["unique_floor_mark_bind_allowed"] is False
    assert food["use_section_label_as_floor_polygon_target"] is False
    assert food["retain_parent_room_identity"] is True
    office = cursor_open_plan_section_cross_view_bind(
        proposed_room_label="OFFICE",
        section_label_tokens=("FOOD PREP", "WASH UP", "DRY STORE"),
        candidate_count=1,
    )
    assert office["matched_open_plan_section"] is False
    assert office["skip_unique_cross_view_bind"] is False
    assert office["unique_floor_mark_bind_allowed"] is False
    many = cursor_open_plan_section_cross_view_bind(
        proposed_room_label="OFFICE",
        section_label_tokens=("FOOD PREP",),
        candidate_count=2,
    )
    assert many["skip_unique_cross_view_bind"] is True


def test_title_strip_section_label_with_mm_and_other_name_is_omitted():
    words = (
        {"text": "FOOD", "block_no": 1, "page_index": 2, "bbox": (40.0, 60.0, 50.0, 80.0)},
        {"text": "PREP", "block_no": 1, "page_index": 2, "bbox": (40.0, 40.0, 50.0, 58.0)},
        {"text": "DRY", "block_no": 2, "page_index": 2, "bbox": (10.0, 10.0, 30.0, 18.0)},
        {"text": "STORE", "block_no": 2, "page_index": 2, "bbox": (32.0, 10.0, 50.0, 18.0)},
        {"text": "COLD", "block_no": 2, "page_index": 2, "bbox": (60.0, 10.0, 80.0, 18.0)},
        {"text": "ROOM", "block_no": 2, "page_index": 2, "bbox": (82.0, 10.0, 100.0, 18.0)},
        {"text": "3950", "block_no": 2, "page_index": 2, "bbox": (10.0, 20.0, 30.0, 28.0)},
    )
    labels = cursor_open_plan_section_label_receipts(
        words, section_label_tokens=("FOOD PREP", "DRY STORE"),
    )
    texts = [row["text"] for row in labels]
    assert texts == ["FOOD PREP"]
    parent = cursor_parent_box_from_open_plan_section_labels(labels)
    assert parent["pages"][0]["parent_room_box"] == [40.0, 40.0, 50.0, 80.0]


def test_section_boundary_stays_ambiguous_without_exclusive_hatch():
    labels = (
        {"text": "ZONEA", "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "bbox": (80.0, 10.0, 90.0, 20.0)},
    )
    marks = (
        {"code": "FT9", "x": 15.0, "y": 15.0},
        {"code": "FT8", "x": 85.0, "y": 15.0},
    )
    ambiguous = cursor_open_plan_section_boundary_receipt(
        section_labels=labels, finish_marks=marks,
    )
    assert ambiguous["section_boundary_ambiguous"] is True
    assert ambiguous["exclusive_hatch_for_one_section"] is False
    assert ambiguous["independent_section_quantity_allowed"] is False
    assert ambiguous["unique_floor_mark_bind_allowed"] is False
    exclusive = cursor_open_plan_section_boundary_receipt(
        section_labels=labels,
        finish_marks=marks,
        hatch_regions=((5.0, 5.0, 25.0, 25.0),),
    )
    assert exclusive["exclusive_hatch_for_one_section"] is True
    assert exclusive["section_boundary_ambiguous"] is False
    assert exclusive["independent_section_quantity_allowed"] is False
    assert exclusive["issue_section_quantity_from_hatch"] is False
    hatch_qty = cursor_hatch_cannot_issue_section_quantity(
        exclusive_hatch_for_one_section=True,
        hatch_tick_regions=({"bbox": [5.0, 5.0, 6.0, 6.0], "hatch_tick": True},),
        hatch_regions=((5.0, 5.0, 25.0, 25.0),),
    )
    assert hatch_qty["exclusive_hatch_for_one_section"] is True
    assert hatch_qty["issue_section_quantity_from_hatch"] is False
    assert hatch_qty["independent_section_quantity_allowed"] is False
    assert hatch_qty["unique_floor_mark_bind_allowed"] is False
    assert hatch_qty["measurement_authorized"] is False
    assert hatch_qty["commercial_publishable"] is False
    empty_hatch = cursor_hatch_cannot_issue_section_quantity()
    assert empty_hatch["issue_section_quantity_from_hatch"] is False
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        hatch_tick_regions=({"bbox": [1.0, 1.0, 2.0, 2.0]},),
    )
    assert gate["issue_section_quantity_from_hatch"] is False
    assert gate["hatch_ticks_cannot_issue_section_quantity"] is True
    assert gate["unique_floor_mark_bind_allowed"] is False


def test_finish_scope_packet_from_pdf_bytes_recovers_stacked_section_names():
    empty = cursor_finish_scope_packet_from_extractor(None)
    assert empty["label_rows"] == []
    assert empty["unique_floor_mark_bind_allowed"] is False
    assert empty["issue_section_quantity_from_hatch"] is False
    doc = fitz.open()
    page = doc.new_page(width=80, height=80)
    page.insert_text((12, 18), "FOOD")
    page.insert_text((12, 30), "PREP")
    page.insert_text((40, 18), "DRY")
    page.insert_text((40, 30), "STORE")
    payload = doc.tobytes()
    doc.close()
    packet = cursor_finish_scope_packet_from_pdf_bytes(payload)
    names = {row["text"] for row in packet.get("label_rows") or ()}
    assert "FOOD PREP" in names
    assert packet["unique_floor_mark_bind_allowed"] is False


def test_finish_scope_packet_from_source_reuses_holder_without_assigning_extractor():
    doc = fitz.open()
    page = doc.new_page(width=80, height=80)
    page.insert_text((12, 18), "WORK")
    page.insert_text((12, 30), "ZONE")
    payload = doc.tobytes()
    doc.close()
    source = type("Source", (), {})()
    first = cursor_finish_scope_packet_from_source(
        source, source_bytes=payload, extra_codes=("ZZQ",),
    )
    names = {row["text"] for row in first.get("label_rows") or ()}
    assert "WORK ZONE" in names
    assert "ZZQ" in (first.get("extra_codes") or ())
    assert first["unique_floor_mark_bind_allowed"] is False
    assert first["measurement_authorized"] is False
    assert first["commercial_publishable"] is False
    assert getattr(source, "_extractor", None) is None
    assert getattr(source, "_cursor_finish_scope_holder", None) is not None
    second = cursor_finish_scope_packet_from_source(
        source, source_bytes=b"not-a-pdf",
    )
    reused = {row["text"] for row in second.get("label_rows") or ()}
    assert "WORK ZONE" in reused
    assert second["measurement_authorized"] is False
    empty = cursor_finish_scope_packet_from_source(None)
    assert empty["label_rows"] == []
    assert empty["unique_floor_mark_bind_allowed"] is False
    blocked = cursor_finish_scope_packet_from_pdf_bytes(b"nope")
    assert blocked["label_rows"] == []
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        label_rows=first.get("label_rows") or (),
    )
    assert exclusive["skip_unique_bind"] is False


def test_empty_tokens_and_empty_label_rows_do_not_skip_a_section_name():
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
    )
    assert gate["skip_unique_bind"] is False
    assert gate["unique_floor_mark_bind_allowed"] is False


def test_plan_sheet_room_labels_include_stacked_cad_names_not_one_word_rooms():
    stacked = (
        {"text": "FOOD", "block_no": 1, "page_index": 0, "bbox": (10.0, 10.0, 18.0, 18.0)},
        {"text": "PREP", "block_no": 1, "page_index": 0, "bbox": (10.0, 20.0, 18.0, 28.0)},
        {"text": "WASH", "block_no": 1, "page_index": 0, "bbox": (40.0, 10.0, 48.0, 18.0)},
        {"text": "UP", "block_no": 1, "page_index": 0, "bbox": (40.0, 20.0, 48.0, 28.0)},
        {"text": "DRY", "block_no": 1, "page_index": 0, "bbox": (70.0, 10.0, 78.0, 18.0)},
        {"text": "STORE", "block_no": 1, "page_index": 0, "bbox": (70.0, 20.0, 78.0, 28.0)},
        {"text": "OFFICE", "block_no": 2, "page_index": 0, "bbox": (200.0, 10.0, 230.0, 18.0)},
    )
    rows = cursor_plan_sheet_room_label_receipts(stacked)
    names = {row["text"] for row in rows}
    assert "FOOD PREP" in names
    assert "WASH UP" in names
    assert "DRY STORE" in names
    assert "OFFICE" not in names
    parent = ((0.0, 0.0), (100.0, 0.0), (100.0, 40.0), (0.0, 40.0))
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        wall_bounded_polygon_pdf_pts=parent,
        label_rows=rows,
    )
    assert gate["skip_unique_bind"] is True


def test_drafting_phrases_are_not_room_names():
    words = (
        {"text": "FLOOR", "block_no": 1, "page_index": 0, "bbox": (10.0, 10.0, 22.0, 18.0)},
        {"text": "FINISH", "block_no": 1, "page_index": 0, "bbox": (24.0, 10.0, 40.0, 18.0)},
        {"text": "TRANSITION", "block_no": 1, "page_index": 0, "bbox": (42.0, 10.0, 70.0, 18.0)},
        {"text": "THIS", "block_no": 2, "page_index": 0, "bbox": (10.0, 30.0, 22.0, 38.0)},
        {"text": "AREA", "block_no": 2, "page_index": 0, "bbox": (24.0, 30.0, 40.0, 38.0)},
        {"text": "SHOWN", "block_no": 3, "page_index": 0, "bbox": (10.0, 50.0, 28.0, 58.0)},
        {"text": "DASHED", "block_no": 3, "page_index": 0, "bbox": (30.0, 50.0, 52.0, 58.0)},
        {"text": "COLD", "block_no": 4, "page_index": 0, "bbox": (10.0, 70.0, 22.0, 78.0)},
        {"text": "ROOM", "block_no": 4, "page_index": 0, "bbox": (24.0, 70.0, 40.0, 78.0)},
        {"text": "STAFF", "block_no": 5, "page_index": 0, "bbox": (50.0, 70.0, 66.0, 78.0)},
        {"text": "ROOM", "block_no": 5, "page_index": 0, "bbox": (68.0, 70.0, 84.0, 78.0)},
        {"text": "FOOD", "block_no": 6, "page_index": 0, "bbox": (10.0, 90.0, 22.0, 98.0)},
        {"text": "PREP", "block_no": 6, "page_index": 0, "bbox": (10.0, 100.0, 22.0, 108.0)},
    )
    names = {row["text"] for row in cursor_plan_sheet_room_label_receipts(words)}
    assert "FLOOR FINISH TRANSITION" not in names
    assert "THIS AREA" not in names
    assert "SHOWN DASHED" not in names
    assert "COLD ROOM" in names
    assert "STAFF ROOM" in names
    assert "FOOD PREP" in names


def test_title_strip_room_names_cannot_unique_own_finish_marks():
    words = (
        {"text": "DRY", "block_no": 2, "page_index": 2, "bbox": (10.0, 10.0, 30.0, 18.0)},
        {"text": "STORE", "block_no": 2, "page_index": 2, "bbox": (32.0, 10.0, 50.0, 18.0)},
        {"text": "COLD", "block_no": 2, "page_index": 2, "bbox": (60.0, 10.0, 80.0, 18.0)},
        {"text": "ROOM", "block_no": 2, "page_index": 2, "bbox": (82.0, 10.0, 100.0, 18.0)},
        {"text": "3950", "block_no": 2, "page_index": 2, "bbox": (10.0, 20.0, 30.0, 28.0)},
        {"text": "150", "block_no": 2, "page_index": 2, "bbox": (60.0, 20.0, 78.0, 28.0)},
        {"text": "OFFICE", "block_no": 3, "page_index": 2, "bbox": (10.0, 80.0, 40.0, 90.0)},
    )
    strips = cursor_title_strip_room_name_receipts(words)
    names = sorted(set(row["text"] for row in strips))
    assert {"COLD ROOM", "DRY STORE"} <= set(names)
    assert "OFFICE" not in names
    notes = (
        {"text": "AN", "block_no": 9, "page_index": 2, "bbox": (10.0, 10.0, 18.0, 18.0)},
        {"text": "ASSUMED", "block_no": 9, "page_index": 2, "bbox": (20.0, 10.0, 50.0, 18.0)},
        {"text": "HEIGHT", "block_no": 9, "page_index": 2, "bbox": (52.0, 10.0, 80.0, 18.0)},
        {"text": "OF", "block_no": 9, "page_index": 2, "bbox": (82.0, 10.0, 90.0, 18.0)},
        {"text": "ALL", "block_no": 9, "page_index": 2, "bbox": (200.0, 10.0, 220.0, 18.0)},
        {"text": "GLAZING", "block_no": 9, "page_index": 2, "bbox": (222.0, 10.0, 260.0, 18.0)},
        {"text": "TO", "block_no": 9, "page_index": 2, "bbox": (262.0, 10.0, 274.0, 18.0)},
        {"text": "COMPLY", "block_no": 9, "page_index": 2, "bbox": (276.0, 10.0, 310.0, 18.0)},
        {"text": "2040", "block_no": 9, "page_index": 2, "bbox": (10.0, 22.0, 30.0, 30.0)},
    )
    assert cursor_title_strip_room_name_receipts(notes) == ()
    assert all(row["unique_floor_mark_bind_allowed"] is False for row in strips)
    receipt = compile_cursor_raster_recognition(
        _box_faces(),
        source_sha256="c" * 64,
        page_index=2,
        source_words=words,
        registration=authenticate_raster_vector_registration(
            dpi=144, source_image_sha256="c" * 64,
        ),
    )
    section = receipt["max_canonical_handoff"]["open_plan_section_evidence"]
    assert {"COLD ROOM", "DRY STORE"} <= set(section["title_strip_room_names"])
    assert "OFFICE" not in section["title_strip_room_names"]
    cold = cursor_skip_unique_floor_mark_registrar_for_support_box(
        proposed_room_label="COLD ROOM",
        title_strip_label_tokens=names,
        marks=({"code": "EPX", "x": 20.0, "y": 20.0},),
        box=(10.0, 10.0, 40.0, 40.0),
    )
    assert cold["matched_title_strip"] is True
    assert cold["skip_wall_bounded_unique_mark_registrar"] is True
    assert cold["unique_floor_mark_bind_allowed"] is False
    office = cursor_open_plan_section_cross_view_bind(
        proposed_room_label="OFFICE",
        title_strip_label_tokens=names,
        candidate_count=1,
    )
    assert office["matched_title_strip"] is False
    assert office["skip_unique_cross_view_bind"] is False
    epx = cursor_open_plan_section_cross_view_bind(
        proposed_room_label="COLD ROOM",
        title_strip_label_tokens=names,
        candidate_count=1,
    )
    assert epx["skip_unique_cross_view_bind"] is True


def test_plan_sheet_finish_code_counts_flag_competing_same_code():
    marks = (
        {"code": "FT9", "x": 1.0, "y": 1.0},
        {"code": "FT9", "x": 2.0, "y": 2.0},
        {"code": "WA12", "x": 3.0, "y": 3.0},
    )
    counts = cursor_plan_sheet_finish_code_counts(marks)
    assert counts["counts"]["FT9"] == 2
    assert counts["counts"]["WA12"] == 1
    assert counts["competing_codes"] == ["FT9"]
    assert counts["unique_floor_mark_bind_allowed"] is False
    assert counts["unique_plan_occurrence"] is False
    assert counts["pick_winner"] is False
    empty = cursor_plan_sheet_finish_code_counts(())
    assert empty["competing_codes"] == []
    assert empty["unique_floor_mark_bind_allowed"] is None


def test_registrar_mark_adapter_is_not_a_unique_registered_region():
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), "FT9")
    page.insert_text((80, 40), "WA12")
    marks = cursor_plan_sheet_finish_marks_for_registrar(page, page_index=0)
    codes = {row["code"] for row in marks}
    assert "FT9" in codes
    assert "WA12" in codes
    assert all(row["registered_region"] is False for row in marks)
    assert all({"code", "x", "y"} <= set(row) for row in marks)
    doc.close()


def test_open_plan_section_finish_handoff_skips_wall_bounded_unique_mark():
    words = (
        {"text": "ZONEA", "block_no": 1, "page_index": 2, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "block_no": 2, "page_index": 2, "bbox": (80.0, 40.0, 90.0, 50.0)},
        {"text": "FT9", "block_no": 3, "page_index": 2, "bbox": (12.0, 30.0, 22.0, 40.0)},
        {"text": "FT8", "block_no": 4, "page_index": 2, "bbox": (200.0, 200.0, 210.0, 210.0)},
    )
    packet = cursor_open_plan_section_finish_handoff(
        words,
        section_label_tokens=("ZONEA", "ZONEB"),
        proposed_room_labels=("ZONEA", "OFFICE"),
    )
    assert packet["skip_wall_bounded_unique_mark_registrar"] is True
    assert packet["unique_section_finish"] is False
    assert packet["unique_floor_mark_bind_allowed"] is False
    assert packet["claimed_mark"]["unique_floor_mark_bind_allowed"] is False
    assert packet["same_block_dimension_tokens"] == []
    assert packet["section_polygon_invented"] is False
    assert packet["parent_box_is_wall"] is False
    assert packet["title_strip_room_names"] == []
    by_label = {
        row["proposed_room_label"]: row for row in packet["room_label_decisions"]
    }
    assert by_label["ZONEA"]["skip_wall_bounded_unique_mark_registrar"] is True
    assert by_label["OFFICE"]["skip_wall_bounded_unique_mark_registrar"] is None
    assert "FT9" in packet["section_vs_parent"]["distinct_finish_codes_in_parent"]
    assert "FT8" not in packet["section_vs_parent"]["distinct_finish_codes_in_parent"]


def test_claimed_xy_does_not_unique_bind_competing_same_code_marks():
    marks = (
        {"code": "FT9", "x": 15.0, "y": 15.0, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"code": "FT9", "x": 85.0, "y": 45.0, "bbox": (80.0, 40.0, 90.0, 50.0)},
        {"code": "FT8", "x": 200.0, "y": 200.0, "bbox": (195.0, 195.0, 205.0, 205.0)},
    )
    labels = (
        {"text": "ZONEA", "page_index": 2, "bbox": (30.0, 10.0, 40.0, 20.0)},
        {"text": "ZONEB", "page_index": 2, "bbox": (50.0, 10.0, 60.0, 20.0)},
    )
    competing = cursor_competing_same_code_plan_marks(marks, claimed_x=12.0, claimed_y=12.0)
    assert competing["same_code_count"] == 2
    assert competing["codes"] == ["FT9"]
    assert competing["unique_plan_occurrence"] is False
    assert competing["pick_winner"] is False
    section = cursor_unique_floor_mark_bind_for_claimed_xy(
        proposed_room_label="ZONEA",
        section_labels=labels,
        marks=marks,
        claimed_x=12.0,
        claimed_y=12.0,
    )
    assert section["matched_open_plan_section"] is True
    assert section["unique_floor_mark_bind_allowed"] is False
    assert section["claimed_inside_section_label"] is False
    assert section["same_code_count"] == 2
    office = cursor_unique_floor_mark_bind_for_claimed_xy(
        proposed_room_label="OFFICE",
        section_labels=labels,
        marks=marks,
        claimed_x=12.0,
        claimed_y=12.0,
    )
    assert office["matched_open_plan_section"] is False
    assert office["unique_floor_mark_bind_allowed"] is False
    assert office["same_code_count"] == 2


def test_same_block_dimension_tokens_are_not_section_area():
    words = (
        {"text": "ZONEA", "block_no": 1, "page_index": 2, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "4500", "block_no": 1, "page_index": 2, "bbox": (10.0, 22.0, 20.0, 32.0)},
        {"text": "3200", "block_no": 9, "page_index": 2, "bbox": (80.0, 80.0, 90.0, 90.0)},
    )
    labels = cursor_open_plan_section_label_receipts(
        words, section_label_tokens=("ZONEA",),
    )
    dims = cursor_same_native_block_dimension_tokens(words, labels)
    assert [row["text"] for row in dims] == ["4500"]
    assert dims[0]["unique_section_owner"] is False
    assert dims[0]["measurement_authorized"] is False
    crowded = words + tuple(
        {"text": str(4600 + i), "block_no": 1, "page_index": 2,
         "bbox": (10.0, 40.0 + i, 20.0, 50.0 + i)}
        for i in range(5)
    )
    assert len(cursor_same_native_block_dimension_tokens(
        crowded, labels, max_rows=2,
    )) == 2
    assert cursor_same_native_block_dimension_tokens(
        crowded, labels, max_rows=0,
    ) == ()
    legend = ({
        "kind": "packed_legend_row",
        "page_index": 2,
        "bbox_pdf_pts": (10.0, 22.0, 20.0, 32.0),
    },)
    assert cursor_same_native_block_dimension_tokens(words, labels, negatives=legend) == ()


def test_half_parent_cover_is_not_exclusive_room_identity():
    half = cursor_parent_floor_covered_by_support_box(
        parent_intersection_area=50.0,
        parent_area=100.0,
        box_intersection_area=20.0,
        box_area=80.0,
    )
    assert half["skip_half_cover_unique_bind"] is True
    assert half["overlap_gate_allowed"] is False
    assert half["min_parent_cover"] == 0.95
    covered = cursor_parent_floor_covered_by_support_box(
        parent_intersection_area=96.0,
        parent_area=100.0,
        box_intersection_area=20.0,
        box_area=80.0,
    )
    assert covered["overlap_gate_allowed"] is True
    assert covered["skip_half_cover_unique_bind"] is False
    assert covered["unique_floor_mark_bind_allowed"] is False
    empty = cursor_parent_floor_covered_by_support_box()
    assert empty["overlap_gate_allowed"] is False


def test_schedule_definition_extra_codes_drop_incomplete_and_never_harvest_legend():
    packet = cursor_extra_codes_from_schedule_definitions(
        {"FT3": [{"code": "FT3"}], "FPB": [{"code": "FPB"}], "EPX": [{"code": "EPX"}]},
        incomplete_definition_codes=("EPX",),
    )
    assert packet["extra_codes"] == ("FPB", "FT3")
    assert "EPX" in packet["incomplete_definition_codes"]
    assert packet["legend_harvest"] is False
    assert packet["named_plan_allowlist"] is False
    rows = cursor_extra_codes_from_schedule_definitions(
        (
            {"code": "WA06", "status": "corroborated"},
            {"code": "AIR", "status": "incomplete"},
        )
    )
    assert rows["extra_codes"] == ("WA06",)
    assert "AIR" in rows["incomplete_definition_codes"]
    empty = cursor_extra_codes_from_schedule_definitions()
    assert empty["extra_codes"] == ()
    unioned = cursor_union_caller_extra_codes(
        packet,
        ("FT3", "WFPB"),
        {"extra_codes": ("FPB", "FT3")},
        "LEGEND",
    )
    assert unioned["extra_codes"] == ("FPB", "FT3", "WFPB")
    assert unioned["legend_harvest"] is False
    assert unioned["named_plan_allowlist"] is False
    assert unioned["measurement_authorized"] is False
    from types import SimpleNamespace

    stamped = SimpleNamespace(cursor_extra_codes=("ZZQ", "WFPB"))
    from_source = cursor_extra_codes_from_source(stamped)
    assert from_source["extra_codes"] == ("WFPB", "ZZQ") or set(from_source["extra_codes"]) == {
        "WFPB",
        "ZZQ",
    }
    assert from_source["legend_harvest"] is False
    assert from_source["measurement_authorized"] is False
    live_src = SimpleNamespace(
        cursor_raster_recognition_live={"extra_codes": ["ZZQ"]},
        raw_definitions={"FT9": [{"code": "FT9", "status": "corroborated"}]},
    )
    mixed = cursor_extra_codes_for_finish_scope_packet(
        live_src,
        ({"code": "FT3"}, {"code": "ZZQ"}),
    )
    assert "ZZQ" in mixed
    assert "FT3" in mixed
    assert "FT9" in mixed
    assert "LEGEND" not in mixed
    none_src = cursor_extra_codes_from_source(None)
    assert none_src["extra_codes"] == ()
    empty_marks = cursor_extra_codes_for_finish_scope_packet(stamped, ())
    assert "ZZQ" in empty_marks
    assert empty_marks  # same-sheet empty occurrence marks still keep source codes


def test_extra_codes_from_claim_survive_live_copied_floor_tuple():
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_stamp_source_extra_codes,
    )

    empty = cursor_extra_codes_from_claim(None)
    assert empty["extra_codes"] == ()
    assert empty["measurement_authorized"] is False
    assert empty["legend_harvest"] is False
    parent = type("Floor", (), {})()
    other = type("Floor", (), {})()
    cursor_stamp_source_extra_codes(parent, extra_codes=("ZZQ", "WFPB"))
    claim = type("Claim", (), {})()
    claim.canonical_floors = (parent, other)
    from_floors = cursor_extra_codes_from_claim(claim)
    assert "ZZQ" in from_floors["extra_codes"]
    assert "WFPB" in from_floors["extra_codes"]
    assert from_floors["measurement_authorized"] is False
    assert from_floors["commercial_publishable"] is False
    assert from_floors["unique_floor_mark_bind_allowed"] is False
    runtime = type("Source", (), {})()
    cursor_stamp_source_extra_codes(runtime, extra_codes=("FT9",))
    runtime_claim = type("Claim", (), {})()
    runtime_claim.section_source_runtime = runtime
    runtime_claim.canonical_floors = ()
    from_runtime = cursor_extra_codes_from_claim(runtime_claim)
    assert "FT9" in from_runtime["extra_codes"]
    assert from_runtime["legend_harvest"] is False
    blocked = cursor_extra_codes_from_claim(object())
    assert blocked["extra_codes"] == ()
    assert blocked["measurement_authorized"] is False


def test_shadow_dropin_collects_section_handoffs_without_editing_p1(monkeypatch):
    from pb_source_floor_finish_correspondence_registrar import (
        SourceFloorFinishCorrespondenceRecords,
    )

    handoff = {
        "canonical_floor_id": "floor-parent",
        "proposed_room_label": "WORK ZONE",
        "issue_section_quantity_from_corroborated_figured_area": True,
        "area_record_normalized_m2": 12.5,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "mint_unique_mark_correspondence": False,
    }
    empty = SourceFloorFinishCorrespondenceRecords((), (handoff,))
    captured = {}

    def fake_register(**kwargs):
        captured["section_handoffs_out"] = kwargs.get("section_handoffs_out")
        return empty

    monkeypatch.setattr(
        "pb_source_floor_finish_correspondence_registrar.register_cross_sheet_floor_finish_correspondences",
        fake_register,
    )
    records, rows = cursor_register_cross_sheet_floor_finish_with_section_handoffs(
        source=object(),
        cross_view_area=object(),
        canonical_floors=object(),
    )
    assert captured["section_handoffs_out"] == []
    assert len(records) == 0
    assert rows[0]["proposed_room_label"] == "WORK ZONE"
    assert rows[0]["mint_unique_mark_correspondence"] is False
    assert rows[0]["commercial_publishable"] is False


def test_rcp_unique_bind_skipped_for_section_not_exclusive_room():
    floors = type("Floors", (), {})()
    floors.open_plan_section_handoffs = (
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
        },
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WASH ZONE",
        },
    )
    section = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label="WORK ZONE",
        floors=floors,
    )
    assert section["skip_register_rcp_with_target_box"] is True
    assert section["skip_unique_bind"] is True
    assert section["measurement_authorized"] is False
    assert section["commercial_publishable"] is False
    reverse_alias = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label="ZONE WORK",
        floors=floors,
    )
    assert reverse_alias["skip_register_rcp_with_target_box"] is True
    exclusive = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label="TEST ROOM",
        floors=floors,
    )
    assert exclusive["skip_register_rcp_with_target_box"] is False
    empty = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label="WORK ZONE",
        floors=None,
    )
    assert empty["skip_register_rcp_with_target_box"] is False


def test_tgt_in_floor_alone_is_not_exclusive_room_identity():
    tokens = ("FOOD PREP", "WASH UP", "DRY STORE")
    section = cursor_tgt_in_floor_is_not_exclusive_room(
        floor_in_tgt=False,
        tgt_in_floor=True,
        proposed_room_label="FOOD PREP",
        section_label_tokens=tokens,
    )
    assert section["skip_tgt_in_floor_unique_bind"] is True
    assert section["overlap_gate_allowed"] is False
    assert section["tgt_in_floor_unique_bind_forbidden"] is True
    inside_parent = cursor_tgt_in_floor_is_not_exclusive_room(
        floor_in_tgt=False,
        tgt_in_floor=True,
        proposed_room_label="OFFICE",
        section_label_tokens=tokens,
    )
    assert inside_parent["skip_tgt_in_floor_unique_bind"] is True
    assert inside_parent["overlap_gate_allowed"] is False
    exclusive = cursor_tgt_in_floor_is_not_exclusive_room(
        floor_in_tgt=True,
        tgt_in_floor=True,
        proposed_room_label="OFFICE",
        section_label_tokens=tokens,
    )
    assert exclusive["skip_tgt_in_floor_unique_bind"] is False
    assert exclusive["overlap_gate_allowed"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    both_section = cursor_tgt_in_floor_is_not_exclusive_room(
        floor_in_tgt=True,
        tgt_in_floor=True,
        proposed_room_label="FOOD PREP",
        section_label_tokens=tokens,
    )
    assert both_section["skip_tgt_in_floor_unique_bind"] is True
    assert both_section["overlap_gate_allowed"] is False


def test_section_names_inside_parent_ignore_physical_room_id_and_lone_labels():
    parent = ((0.0, 0.0), (100.0, 0.0), (100.0, 80.0), (0.0, 80.0))
    rows = (
        {"text": "FOOD PREP", "bbox": (10.0, 10.0, 20.0, 18.0)},
        {"text": "WASH UP", "bbox": (40.0, 10.0, 50.0, 18.0)},
        {"text": "DRY STORE", "bbox": (70.0, 10.0, 85.0, 18.0)},
        {"text": "OFFICE", "bbox": (200.0, 10.0, 220.0, 18.0)},
    )
    inside = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="FOOD PREP",
        label_rows=rows,
        parent_polygon_pdf_pts=parent,
    )
    assert inside["physical_room_id_not_used"] is True
    assert inside["section_label_tokens"] == ("FOOD PREP", "WASH UP", "DRY STORE")
    assert inside["skip_unique_bind"] is True
    lone = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="OFFICE",
        label_rows=({"text": "OFFICE", "bbox": (10.0, 10.0, 20.0, 18.0)},),
        parent_polygon_pdf_pts=parent,
    )
    assert lone["section_label_tokens"] == ()
    assert lone["skip_unique_bind"] is False
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        wall_bounded_polygon_pdf_pts=parent,
        label_rows=rows,
    )
    assert gate["skip_unique_bind"] is True
    assert gate["physical_room_id_not_used"] is True


def test_reverse_alias_of_one_name_is_not_two_sections():
    parent = ((0.0, 0.0), (40.0, 0.0), (40.0, 30.0), (0.0, 30.0))
    rows = (
        {"text": "FOOD PREP", "bbox": (10.0, 10.0, 20.0, 18.0)},
        {"text": "PREP FOOD", "bbox": (10.0, 10.0, 20.0, 18.0)},
    )
    leaked = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="FOOD PREP",
        label_rows=rows,
        parent_polygon_pdf_pts=parent,
    )
    assert leaked["distinct_name_count"] == 1
    assert leaked["skip_unique_bind"] is False
    assert leaked["section_label_tokens"] == ()
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        wall_bounded_polygon_pdf_pts=parent,
        label_rows=rows,
    )
    assert gate["skip_unique_bind"] is False
    assert gate["unique_floor_mark_bind_allowed"] is False


def test_named_label_skips_when_sheet_finish_code_competes():
    rows = (
        {"text": "FOOD PREP", "bbox": (10.0, 10.0, 20.0, 18.0), "page_index": 10},
    )
    marks = (
        {"code": "FT3", "x": 12.0, "y": 12.0},
        {"code": "FT3", "x": 80.0, "y": 80.0},
        {"code": "FT3", "x": 90.0, "y": 90.0},
        {"code": "FT3", "x": 100.0, "y": 20.0},
        {"code": "FT3", "x": 110.0, "y": 20.0},
    )
    leak = ((0.0, 0.0), (40.0, 0.0), (40.0, 30.0), (0.0, 30.0))
    section = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        marks=marks,
        box=(0.0, 0.0, 30.0, 30.0),
        wall_bounded_polygon_pdf_pts=leak,
        label_rows=rows,
        parent_page_id="11",
    )
    assert section["skip_unique_bind"] is True
    assert section["matched_named_label"] is True
    assert "FT3" in section["competing_sheet_codes_in_box"]
    office = cursor_section_not_room_bind_gate(
        proposed_room_label="OFFICE",
        section_label_tokens=(),
        candidate_count=1,
        marks=marks,
        box=(0.0, 0.0, 30.0, 30.0),
        wall_bounded_polygon_pdf_pts=leak,
        label_rows=rows,
        parent_page_id="11",
    )
    assert office["skip_unique_bind"] is False
    lone = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        marks=({"code": "FT3", "x": 12.0, "y": 12.0},),
        box=(0.0, 0.0, 30.0, 30.0),
        wall_bounded_polygon_pdf_pts=leak,
        label_rows=rows,
        parent_page_id="11",
    )
    assert lone["skip_unique_bind"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        section_label_tokens=(),
        candidate_count=1,
        marks=(
            {"code": "FT1", "x": 12.0, "y": 12.0, "page_index": 0},
            {"code": "FT1", "x": 80.0, "y": 80.0, "page_index": 1},
        ),
        box=(0.0, 0.0, 30.0, 30.0),
        wall_bounded_polygon_pdf_pts=leak,
        label_rows=(
            {"text": "TEST ROOM", "bbox": (10.0, 10.0, 20.0, 18.0), "page_index": 0},
        ),
        parent_page_id="1",
    )
    assert exclusive["skip_unique_bind"] is False
    in_box_foreign = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        section_label_tokens=(),
        candidate_count=1,
        marks=(
            {"code": "FT1", "x": 12.0, "y": 12.0, "page_index": 0},
            {"code": "FT1", "x": 14.0, "y": 14.0, "page_index": 1},
        ),
        box=(0.0, 0.0, 30.0, 30.0),
        wall_bounded_polygon_pdf_pts=leak,
        label_rows=(
            {"text": "TEST ROOM", "bbox": (10.0, 10.0, 20.0, 18.0), "page_index": 0},
        ),
        parent_page_id="1",
    )
    assert in_box_foreign["skip_unique_bind"] is False


def test_merge_plan_sheet_marks_retains_occurrence_codes_hidden_by_packet():
    packet = (
        {"code": "FT3", "x": 12.0, "y": 12.0},
        {"code": "FT3", "x": 80.0, "y": 80.0},
    )
    occurrences = (
        {"code": "FT3", "x": 12.0, "y": 12.0},
        {"code": "FPB", "x": 20.0, "y": 40.0},
        {"code": "FPB", "x": 60.0, "y": 40.0},
    )
    merged = cursor_merge_plan_sheet_finish_marks(packet, occurrences)
    codes = [row["code"] for row in merged]
    assert codes.count("FT3") == 2
    assert codes.count("FPB") == 2
    tagged = cursor_merge_plan_sheet_finish_marks(
        ({"code": "FT1", "x": 1.0, "y": 1.0, "page_index": 0},),
        ({"code": "FT1", "x": 2.0, "y": 2.0, "page_index": 1},),
    )
    assert [row.get("page_index") for row in tagged] == [0, 1]
    rows = (
        {"text": "FOOD PREP", "bbox": (10.0, 10.0, 20.0, 18.0), "page_index": 10},
    )
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        marks=merged,
        box=(15.0, 30.0, 25.0, 50.0),
        label_rows=rows,
        parent_page_id="11",
    )
    assert gate["skip_unique_bind"] is True
    assert "FPB" in gate["competing_sheet_codes_in_box"]


def test_parent_page_id_drops_foreign_sheet_label_rows():
    parent = ((0.0, 0.0), (100.0, 0.0), (100.0, 80.0), (0.0, 80.0))
    rows = (
        {"text": "FOOD PREP", "bbox": (10.0, 10.0, 20.0, 18.0), "page_index": 6},
        {"text": "WASH UP", "bbox": (40.0, 10.0, 50.0, 18.0), "page_index": 6},
        {"text": "DRY STORE", "bbox": (70.0, 10.0, 85.0, 18.0), "page_index": 6},
        {"text": "DESIGN CRITERIA", "bbox": (12.0, 12.0, 22.0, 20.0), "page_index": 0},
    )
    filtered = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="FOOD PREP",
        label_rows=rows,
        parent_polygon_pdf_pts=parent,
        parent_page_id="7",
    )
    assert "DESIGN CRITERIA" not in filtered["names_inside_parent"]
    assert filtered["skip_unique_bind"] is True
    assert filtered["distinct_name_count"] == 3
    reverse_proposed = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="PREP FOOD",
        label_rows=rows,
        parent_polygon_pdf_pts=parent,
        parent_page_id="7",
    )
    assert reverse_proposed["skip_unique_bind"] is True
    polluted = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="FOOD PREP",
        label_rows=rows,
        parent_polygon_pdf_pts=parent,
    )
    assert "DESIGN CRITERIA" not in polluted["names_inside_parent"]
    exclusive = cursor_open_plan_section_names_inside_parent(
        proposed_room_label="TEST ROOM",
        label_rows=(
            {"text": "TEST ROOM", "bbox": (10.0, 10.0, 20.0, 18.0)},
            {"text": "FLOOR FINISH TRANSITION", "bbox": (30.0, 10.0, 80.0, 18.0)},
            {"text": "DESIGN CRITERIA", "bbox": (12.0, 40.0, 40.0, 48.0)},
        ),
        parent_polygon_pdf_pts=parent,
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["distinct_name_count"] == 1
    assert "FLOOR FINISH TRANSITION" not in exclusive["names_inside_parent"]
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        wall_bounded_polygon_pdf_pts=parent,
        label_rows=rows,
        parent_page_id="7",
    )
    assert gate["skip_unique_bind"] is True
    assert "DESIGN CRITERIA" not in gate["names_inside_parent"]


def test_section_not_room_bind_gate_skips_section_and_half_cover():
    tokens = ("FOOD PREP", "WASH UP", "DRY STORE")
    section = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=tokens,
        candidate_count=1,
        parent_intersection_area=96.0,
        parent_area=100.0,
        box_intersection_area=20.0,
        box_area=80.0,
        wall_bounded_polygon_pdf_pts=((0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)),
        target_box_pdf_pts=(1.0, 1.0, 4.0, 3.0),
    )
    assert section["skip_unique_bind"] is True
    assert section["unique_floor_mark_bind_allowed"] is False
    assert section["skip_register_rcp_with_target_box"] is True
    assert section["target_box_used_as_room_polygon"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="OFFICE",
        section_label_tokens=tokens,
        candidate_count=1,
        parent_intersection_area=96.0,
        parent_area=100.0,
        box_intersection_area=20.0,
        box_area=80.0,
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    half = cursor_section_not_room_bind_gate(
        proposed_room_label="OFFICE",
        section_label_tokens=tokens,
        candidate_count=1,
        parent_intersection_area=50.0,
        parent_area=100.0,
        box_intersection_area=20.0,
        box_area=80.0,
    )
    assert half["skip_unique_bind"] is True
    competing = cursor_section_not_room_bind_gate(
        proposed_room_label="OFFICE",
        section_label_tokens=tokens,
        marks=(
            {"code": "FT3", "x": 1.0, "y": 1.0},
            {"code": "FT3", "x": 2.0, "y": 2.0},
        ),
        box=(0.0, 0.0, 5.0, 5.0),
    )
    assert competing["skip_unique_bind"] is True


def test_figured_box_with_one_parent_section_is_extent_candidate_not_room():
    parent = ((300.0, 500.0), (700.0, 500.0), (700.0, 1200.0), (300.0, 1200.0))
    rows = (
        {"text": "FOOD PREP", "bbox": (443.0, 632.0, 461.0, 699.0), "page_index": 10},
        {"text": "WASH UP", "bbox": (307.0, 644.0, 325.0, 700.0), "page_index": 10},
        {"text": "DRY STORE", "bbox": (313.0, 1047.0, 331.0, 1116.0), "page_index": 10},
    )
    food = cursor_open_plan_section_identities_inside_box(
        proposed_room_label="FOOD PREP",
        label_rows=rows,
        box=(405.0, 578.0, 600.0, 811.0),
        parent_polygon_pdf_pts=parent,
        parent_page_id="11",
    )
    assert food["exactly_one_open_plan_section_in_figured_box"] is True
    assert food["proposed_is_the_section_in_box"] is True
    assert food["unique_floor_mark_bind_allowed"] is False
    assert food["independent_section_quantity_allowed"] is False
    assert food["use_figured_box_as_room_polygon"] is False
    whole = cursor_open_plan_section_identities_inside_box(
        proposed_room_label="FOOD PREP",
        label_rows=rows,
        box=(300.0, 500.0, 700.0, 1200.0),
        parent_polygon_pdf_pts=parent,
        parent_page_id="11",
    )
    assert whole["exactly_one_open_plan_section_in_figured_box"] is False
    office = cursor_open_plan_section_identities_inside_box(
        proposed_room_label="OFFICE",
        label_rows=(
            {"text": "OFFICE", "bbox": (10.0, 10.0, 20.0, 18.0), "page_index": 10},
        ),
        box=(0.0, 0.0, 30.0, 30.0),
        parent_polygon_pdf_pts=((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)),
        parent_page_id="11",
    )
    assert office["exactly_one_open_plan_section_in_figured_box"] is False
    drafting = cursor_open_plan_section_identities_inside_box(
        proposed_room_label="TEST ROOM",
        label_rows=(
            {"text": "TEST ROOM", "bbox": (10.0, 10.0, 20.0, 18.0)},
            {"text": "FLOOR FINISH TRANSITION", "bbox": (12.0, 12.0, 40.0, 20.0)},
        ),
        box=(8.0, 8.0, 22.0, 22.0),
        parent_polygon_pdf_pts=((0.0, 0.0), (80.0, 0.0), (80.0, 40.0), (0.0, 40.0)),
    )
    assert drafting["parent_section_count"] == 1
    assert drafting["exactly_one_open_plan_section_in_figured_box"] is False
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=(),
        candidate_count=1,
        marks=(
            {"code": "FT3", "x": 450.0, "y": 650.0, "page_index": 10},
            {"code": "FT3", "x": 320.0, "y": 1020.0, "page_index": 10},
        ),
        box=(405.0, 578.0, 600.0, 811.0),
        wall_bounded_polygon_pdf_pts=parent,
        label_rows=rows,
        parent_page_id="11",
    )
    assert gate["skip_unique_bind"] is True
    assert gate["proposed_is_the_section_in_box"] is True
    assert gate["use_corroborated_figured_area_as_section"] is True
    assert gate["unique_floor_mark_bind_allowed"] is False
    assert gate["use_figured_box_as_room_polygon"] is False
    assert gate["measurement_authorized"] is False
    assert gate["commercial_publishable"] is False
    handoff = cursor_corroborated_figured_area_section_handoff(gate=gate)
    assert handoff["skip_unique_bind"] is True
    assert handoff["issue_section_quantity_from_corroborated_figured_area"] is True
    assert handoff["scope_kind"] == "open_plan_section"
    assert handoff["mint_unique_mark_correspondence"] is False
    assert handoff["use_figured_box_as_room_polygon"] is False
    assert handoff["drop_occurrence_after_skip"] is False
    assert handoff["measurement_authorized"] is False
    assert handoff["commercial_publishable"] is False
    skipped_only = cursor_corroborated_figured_area_section_handoff(
        gate={"skip_unique_bind": True, "proposed_is_the_section_in_box": False},
    )
    assert skipped_only["issue_section_quantity_from_corroborated_figured_area"] is False
    assert skipped_only["scope_kind"] == "abstain"
    exclusive = cursor_corroborated_figured_area_section_handoff(
        gate={"skip_unique_bind": False},
    )
    assert exclusive["scope_kind"] == "exclusive_room_candidate"
    assert exclusive["mint_unique_mark_correspondence"] is False
    class _Finish:
        open_plan_section_handoffs = (
            {
                "canonical_floor_id": "floor-a",
                "proposed_room_label": "FOOD PREP",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 12.5,
            },
        )
    issued = cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Finish(),
        canonical_floor_id="floor-a",
        corroborated_figured_area_m2=12.5,
    )
    assert issued["issue_section_quantity_from_corroborated_figured_area"] is True
    assert issued["scope_kind"] == "open_plan_section"
    assert issued["mint_unique_mark_correspondence"] is False
    assert issued["measurement_authorized"] is False
    conflict = cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Finish(),
        canonical_floor_id="floor-a",
        corroborated_figured_area_m2=9.0,
    )
    assert conflict["issue_section_quantity_from_corroborated_figured_area"] is False
    assert conflict["reason"] == "figured_area_conflict"
    missing = cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Finish(),
        canonical_floor_id="floor-other",
        corroborated_figured_area_m2=12.5,
    )
    assert missing["reason"] == "no_open_plan_section_handoff"
    class _Tied:
        open_plan_section_handoffs = (
            {
                "canonical_floor_id": "a",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 1.0,
            },
            {
                "canonical_floor_id": "b",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 2.0,
            },
        )
    tied = cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Tied(),
        corroborated_figured_area_m2=1.0,
    )
    assert tied["reason"] == "competing_open_plan_section_handoffs"
    class _Siblings:
        open_plan_section_handoffs = (
            {
                "canonical_floor_id": "parent",
                "proposed_room_label": "FOOD PREP",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 12.5,
            },
            {
                "canonical_floor_id": "parent",
                "proposed_room_label": "WASH UP",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 8.0,
            },
        )
    siblings = cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Siblings(),
        canonical_floor_id="parent",
        corroborated_figured_area_m2=12.5,
    )
    assert siblings["reason"] == "competing_open_plan_section_handoffs"
    food = cursor_open_plan_section_quantity_from_finish_result(
        finish_result=_Siblings(),
        canonical_floor_id="parent",
        proposed_room_label="FOOD PREP",
        corroborated_figured_area_m2=12.5,
    )
    assert food["issue_section_quantity_from_corroborated_figured_area"] is True
    assert food["proposed_room_label"] == "FOOD PREP"
    assert food["mint_unique_mark_correspondence"] is False
    rows = (
        {
            "canonical_floor_id": "floor-a",
            "proposed_room_label": "FOOD PREP",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "area_record_normalized_m2": 12.5,
        },
    )
    from_list = cursor_open_plan_section_quantity_from_handoffs(
        handoffs=rows,
        canonical_floor_id="floor-a",
        corroborated_figured_area_m2=12.5,
    )
    assert from_list["issue_section_quantity_from_corroborated_figured_area"] is True
    assert from_list["mint_unique_mark_correspondence"] is False
    assert from_list["measurement_authorized"] is False
    empty = cursor_open_plan_section_quantity_from_handoffs(
        handoffs=(),
        canonical_floor_id="floor-a",
        corroborated_figured_area_m2=12.5,
    )
    assert empty["reason"] == "no_open_plan_section_handoff"


def test_floors_sidecar_survives_enrich_without_unique_bind_quantity():
    from pb_cross_view_floor_finish_authority import (
        CrossViewFloorFinishResult,
        enrich_live_canonical_floor_finishes,
    )
    from pb_live_canonical_floor_surface import LiveCanonicalFloorSurfaceComposition
    from pb_migration_contracts import EvidenceResolutionStatus
    from pb_source_floor_finish_correspondence_registrar import (
        SourceFloorFinishCorrespondenceRecords,
    )

    handoff = {
        "canonical_floor_id": "floor-parent",
        "proposed_room_label": "WORK ZONE",
        "issue_section_quantity_from_corroborated_figured_area": True,
        "area_record_normalized_m2": 12.5,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    floors = LiveCanonicalFloorSurfaceComposition(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=("test",),
        floors=(),
        source_pages=(1,),
    )
    finishes = CrossViewFloorFinishResult(
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=("test",),
        records=(),
        unresolved_canonical_floor_ids=("floor-parent",),
        open_plan_section_handoffs=(handoff,),
    )
    enriched = enrich_live_canonical_floor_finishes(floors, finishes)
    sidecar = cursor_open_plan_section_handoffs_from_carrier(enriched)
    assert len(sidecar) == 1
    assert sidecar[0]["proposed_room_label"] == "WORK ZONE"
    assert sidecar[0]["measurement_authorized"] is False
    assert sidecar[0]["commercial_publishable"] is False
    issued = cursor_open_plan_section_quantity_from_floors(
        floors=enriched,
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert issued["issue_section_quantity_from_corroborated_figured_area"] is True
    assert issued["mint_unique_mark_correspondence"] is False
    assert issued["measurement_authorized"] is False
    assert issued["commercial_publishable"] is False
    exclusive = cursor_open_plan_section_quantity_from_floors(
        floors=enriched,
        canonical_floor_id="floor-parent",
        proposed_room_label="EXCLUSIVE ROOM",
        corroborated_figured_area_m2=12.5,
    )
    assert exclusive["reason"] == "no_open_plan_section_handoff"
    class _Carrier:
        pass

    attached = cursor_attach_open_plan_section_handoffs(_Carrier(), (handoff,))
    assert cursor_open_plan_section_handoffs_from_carrier(attached)[0][
        "commercial_publishable"
    ] is False
    assert cursor_attach_open_plan_section_handoffs(object(), (handoff,)) is not None
    empty_records = SourceFloorFinishCorrespondenceRecords((), (handoff,))
    assert len(empty_records) == 0
    assert bool(empty_records) is False
    assert empty_records.open_plan_section_handoffs[0]["proposed_room_label"] == (
        "WORK ZONE"
    )
    from_empty_tuple = cursor_open_plan_section_quantity_from_handoffs(
        handoffs=empty_records.open_plan_section_handoffs,
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert from_empty_tuple["issue_section_quantity_from_corroborated_figured_area"] is True
    assert from_empty_tuple["mint_unique_mark_correspondence"] is False
    duplicate = dict(handoff)
    duplicate["proposed_room_label"] = "ZONE WORK"
    merged = cursor_merge_open_plan_section_handoffs(enriched, empty_records, duplicate)
    assert len(merged) == 1
    from_both = cursor_open_plan_section_quantity_from_carriers(
        enriched,
        empty_records,
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert from_both["issue_section_quantity_from_corroborated_figured_area"] is True
    assert from_both["mint_unique_mark_correspondence"] is False
    sibling = dict(handoff)
    sibling["proposed_room_label"] = "WASH ZONE"
    sibling["area_record_normalized_m2"] = 8.0
    tied = cursor_open_plan_section_quantity_from_carriers(
        enriched,
        sibling,
        canonical_floor_id="floor-parent",
        corroborated_figured_area_m2=12.5,
    )
    assert tied["reason"] == "competing_open_plan_section_handoffs"


def test_quantity_from_floors_reads_recoveries_on_live_copied_floor_tuple():
    recovery = {
        "canonical_floor_id": "floor-parent",
        "proposed_room_label": "WORK ZONE",
        "issue_section_quantity_from_corroborated_figured_area": True,
        "area_record_normalized_m2": 12.5,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "mint_unique_mark_correspondence": False,
    }
    parent = type("Floor", (), {})()
    other = type("Floor", (), {})()
    parent.canonical_floor_id = "floor-parent"
    other.canonical_floor_id = "floor-other"
    cursor_attach_open_plan_section_recoveries(parent, (recovery,))
    claim_floors = (parent, other)
    found = cursor_open_plan_section_recoveries_from_floors(claim_floors)
    assert len(found) == 1
    issued = cursor_open_plan_section_quantity_from_floors(
        floors=claim_floors,
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert issued["issue_section_quantity_from_corroborated_figured_area"] is True
    assert issued["mint_unique_mark_correspondence"] is False
    assert issued["measurement_authorized"] is False
    assert issued["commercial_publishable"] is False
    reverse_alias = cursor_open_plan_section_quantity_from_floors(
        floors=claim_floors,
        canonical_floor_id="floor-parent",
        proposed_room_label="ZONE WORK",
        corroborated_figured_area_m2=12.5,
    )
    assert reverse_alias["issue_section_quantity_from_corroborated_figured_area"] is True
    exclusive = cursor_open_plan_section_quantity_from_floors(
        floors=claim_floors,
        canonical_floor_id="floor-parent",
        proposed_room_label="EXCLUSIVE ROOM",
        corroborated_figured_area_m2=12.5,
    )
    assert exclusive["reason"] == "no_open_plan_section_handoff"
    claim = type("Claim", (), {})()
    claim.canonical_floors = claim_floors
    from_claim = cursor_open_plan_section_quantity_from_claim(
        claim,
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert from_claim["issue_section_quantity_from_corroborated_figured_area"] is True
    assert from_claim["measurement_authorized"] is False
    sibling = dict(recovery)
    sibling["proposed_room_label"] = "WASH ZONE"
    sibling["area_record_normalized_m2"] = 8.0
    cursor_attach_open_plan_section_recoveries(parent, (recovery, sibling))
    tied = cursor_open_plan_section_quantity_from_claim(
        claim,
        canonical_floor_id="floor-parent",
        corroborated_figured_area_m2=12.5,
    )
    assert tied["reason"] == "competing_open_plan_section_handoffs"
    unlabeled = cursor_open_plan_section_quantity_from_claim(
        object(),
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert unlabeled["reason"] == "no_open_plan_section_handoff"
    assert unlabeled["measurement_authorized"] is False


def test_open_plan_section_consume_from_claim_is_one_call():
    recovery = {
        "canonical_floor_id": "floor-parent",
        "proposed_room_label": "WORK ZONE",
        "issue_section_quantity_from_corroborated_figured_area": True,
        "skip_unique_bind": True,
        "area_record_normalized_m2": 12.5,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "mint_unique_mark_correspondence": False,
    }
    parent = type("Floor", (), {})()
    parent.canonical_floor_id = "floor-parent"
    cursor_stamp_source_extra_codes(parent, extra_codes=("FT3",))
    cursor_attach_open_plan_section_recoveries(parent, (recovery,))
    cursor_attach_cu30_canonical_handoff(
        parent,
        {"status": "CANDIDATE", "sidecars": ({"open_plan_section_evidence": {}},)},
    )
    claim = type("Claim", (), {})()
    claim.canonical_floors = (parent,)
    consumed = cursor_open_plan_section_consume_from_claim(
        claim,
        canonical_floor_id="floor-parent",
        proposed_room_label="WORK ZONE",
        corroborated_figured_area_m2=12.5,
    )
    assert consumed["issue_section_quantity_from_corroborated_figured_area"] is True
    assert consumed["scope_kind"] == "open_plan_section"
    assert consumed["skip_unique_bind"] is True
    assert consumed["unique_floor_mark_bind_allowed"] is False
    assert consumed["measurement_authorized"] is False
    assert consumed["commercial_publishable"] is False
    assert consumed["mint_unique_mark_correspondence"] is False
    assert consumed["max_tracer_unread"] is True
    assert consumed["extra_codes"] == ("FT3",)
    assert consumed["legend_harvest"] is False
    assert len(consumed["recoveries"]) == 1
    assert consumed["cu30"]["max_tracer_unread"] is True
    sibling = dict(recovery)
    sibling["proposed_room_label"] = "WASH ZONE"
    sibling["area_record_normalized_m2"] = 8.0
    cursor_attach_open_plan_section_recoveries(parent, (recovery, sibling))
    competing = cursor_open_plan_section_consume_from_claim(
        claim,
        canonical_floor_id="floor-parent",
        corroborated_figured_area_m2=12.5,
    )
    assert competing["issue_section_quantity_from_corroborated_figured_area"] is False
    assert competing["skip_unique_bind"] is True
    exclusive = cursor_open_plan_section_consume_from_claim(
        object(),
        canonical_floor_id="floor-parent",
        proposed_room_label="TEST ROOM",
        corroborated_figured_area_m2=12.5,
    )
    assert exclusive["issue_section_quantity_from_corroborated_figured_area"] is False
    assert exclusive["scope_kind"] == "abstain"
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["measurement_authorized"] is False
    assert exclusive["commercial_publishable"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False


def test_plan_sheet_mm_tokens_are_not_a_scale_or_section_box():
    words = (
        {"text": "4000", "bbox": (10.0, 10.0, 30.0, 18.0), "page_index": 0, "block_no": 1},
        {"text": "FT1 Porcelain", "bbox": (5.0, 5.0, 80.0, 14.0), "page_index": 1, "block_no": 2},
        {"text": "3600", "bbox": (10.0, 6.0, 25.0, 12.0), "page_index": 1, "block_no": 2},
    )
    negatives = (
        {"bbox_pdf_pts": (5.0, 5.0, 80.0, 14.0), "page_index": 1},
    )
    rows = cursor_plan_sheet_mm_dimension_tokens(words, negatives=negatives)
    texts = [row["text"] for row in rows]
    assert "4000" in texts
    assert "3600" not in texts
    many = tuple(
        {"text": str(1000 + i), "bbox": (10.0, float(i), 30.0, float(i) + 8.0),
         "page_index": 0, "block_no": 1}
        for i in range(8)
    )
    assert len(cursor_plan_sheet_mm_dimension_tokens(many, max_rows=3)) == 3
    assert cursor_plan_sheet_mm_dimension_tokens(many, max_rows=0) == ()
    assert all(row["paired_section_box"] is False for row in rows)
    assert all(row["measurement_authorized"] is False for row in rows)
    doc = fitz.open()
    try:
        page = doc.new_page(width=200.0, height=200.0)
        page.insert_text((20.0, 40.0), "TEST ROOM", fontsize=10.0)
        page.insert_text((20.0, 60.0), "4000", fontsize=9.0)
        payload = doc.tobytes()
    finally:
        doc.close()
    pkt = cursor_finish_scope_packet_from_pdf_bytes(payload)
    assert pkt["plan_sheet_mm_dimension_tokens_exceed_safety_bound"] is False
    assert any(row.get("text") == "4000" for row in pkt.get("plan_sheet_mm_dimension_tokens") or ())
    assert all(row.get("paired_section_box") is False for row in pkt.get("plan_sheet_mm_dimension_tokens") or ())
    mm = cursor_mm_tokens_are_not_scale_or_section_box(
        pkt.get("plan_sheet_mm_dimension_tokens"),
    )
    assert mm["scale_authority"] is False
    assert mm["paired_section_box"] is False
    assert mm["skip_unique_bind"] is False
    assert mm["measurement_authorized"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        plan_sheet_mm_dimension_tokens=pkt.get("plan_sheet_mm_dimension_tokens"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["scale_authority"] is False
    assert exclusive["paired_section_box"] is False
    assert exclusive["mm_tokens_are_not_scale_or_section_box"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    handoff = cursor_corroborated_figured_area_section_handoff(gate=exclusive)
    assert handoff["scale_authority"] is False
    assert handoff["paired_section_box"] is False
    assert handoff["measurement_authorized"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        plan_sheet_mm_dimension_tokens=pkt.get("plan_sheet_mm_dimension_tokens"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["scale_authority"] is False


def test_same_block_tokens_reach_packet_gate_and_recoveries():
    words = (
        {"text": "WORK", "block_no": 1, "page_index": 0, "bbox": (10.0, 10.0, 30.0, 18.0)},
        {"text": "ZONE", "block_no": 1, "page_index": 0, "bbox": (10.0, 18.0, 30.0, 26.0)},
        {"text": "4500", "block_no": 1, "page_index": 0, "bbox": (10.0, 26.0, 28.0, 34.0)},
        {"text": "3200", "block_no": 9, "page_index": 0, "bbox": (80.0, 80.0, 90.0, 90.0)},
    )
    labels = cursor_plan_sheet_room_label_receipts(words)
    same = cursor_same_native_block_dimension_tokens(words, labels)
    assert [row["text"] for row in same] == ["4500"]
    assert all(row["unique_section_owner"] is False for row in same)
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {
        "same_native_block_dimension_tokens": [dict(row) for row in same],
        "plan_sheet_mm_dimension_tokens": [
            {"text": "4500", "bbox": (10.0, 26.0, 28.0, 34.0), "page_index": 0},
            {"text": "3200", "bbox": (80.0, 80.0, 90.0, 90.0), "page_index": 0},
        ],
        "label_rows": [dict(row) for row in labels],
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert [row["text"] for row in pkt["same_native_block_dimension_tokens"]] == ["4500"]
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        same_native_block_dimension_tokens=pkt.get("same_native_block_dimension_tokens"),
        plan_sheet_mm_dimension_tokens=pkt.get("plan_sheet_mm_dimension_tokens"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["scale_authority"] is False
    assert exclusive["paired_section_box"] is False
    assert exclusive["same_block_tokens_are_not_section_area"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        same_native_block_dimension_tokens=pkt.get("same_native_block_dimension_tokens"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["same_block_tokens_are_not_section_area"] is True
    handoff = cursor_corroborated_figured_area_section_handoff(gate=section_skip)
    assert handoff["same_block_tokens_are_not_section_area"] is True
    assert [row["text"] for row in handoff["same_native_block_dimension_tokens"]] == [
        "4500"
    ]
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        plan_sheet_mm_dimension_tokens=pkt.get("plan_sheet_mm_dimension_tokens"),
        same_native_block_dimension_tokens=pkt.get("same_native_block_dimension_tokens"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["scale_authority"] is False
    assert copied["measurement_authorized"] is False
    assert copied["commercial_publishable"] is False
    assert copied["same_block_tokens_are_not_section_area"] is True
    assert [row["text"] for row in copied["same_native_block_dimension_tokens"]] == [
        "4500"
    ]


def test_false_internal_wall_faces_do_not_skip_exclusive_room_or_invent_walls():
    labels = (
        {"text": "ZONEA", "page_index": 0, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "page_index": 0, "bbox": (80.0, 10.0, 90.0, 20.0)},
    )
    unpaired = ((40.0, 8.0, 42.0, 22.0),)
    assumed = cursor_false_internal_wall_assumption_faces(unpaired, labels)
    sanitised = cursor_false_internal_wall_faces_are_not_walls(assumed)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["measurement_authorized"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "false_internal_wall_assumption_faces": list(assumed),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["false_internal_wall_assumption_faces"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        false_internal_wall_assumption_faces=pkt.get(
            "false_internal_wall_assumption_faces"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["implies_partition_wall"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["false_internal_wall_assumption_is_not_a_wall"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        false_internal_wall_assumption_faces=pkt.get(
            "false_internal_wall_assumption_faces"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["implies_partition_wall"] is False
    handoff = cursor_corroborated_figured_area_section_handoff(gate=section_skip)
    assert handoff["implies_partition_wall"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        false_internal_wall_assumption_faces=pkt.get(
            "false_internal_wall_assumption_faces"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False
    assert copied["false_internal_wall_assumption_faces"][0][
        "false_internal_wall_assumption"
    ] is True


def test_section_transition_gaps_are_not_filled_as_partition_walls():
    raw = ((40.0, 10.0, 40.0, 50.0),)
    sanitised = cursor_section_transition_gaps_are_not_walls(raw)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["filled"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["splits_parent_room"] is False
    assert sanitised["section_polygon_invented"] is False
    assert sanitised["measurement_authorized"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "section_transition_gaps_pdf_pts": list(raw),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["section_transition_gaps_pdf_pts"]) == 1
    assert pkt["section_transition_gaps_pdf_pts"][0]["filled"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        section_transition_gaps_pdf_pts=pkt.get("section_transition_gaps_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["splits_parent_room"] is False
    assert exclusive["implies_partition_wall"] is False
    assert exclusive["section_transition_gap_is_not_a_wall"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        section_transition_gaps_pdf_pts=pkt.get("section_transition_gaps_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["splits_parent_room"] is False
    handoff = cursor_corroborated_figured_area_section_handoff(gate=section_skip)
    assert handoff["splits_parent_room"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        section_transition_gaps_pdf_pts=pkt.get("section_transition_gaps_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["splits_parent_room"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False
    assert copied["section_transition_gaps_pdf_pts"][0]["filled"] is False


def test_label_parent_box_is_not_a_wall_or_room_polygon():
    labels = (
        {"text": "ZONEA", "page_index": 0, "bbox": (10.0, 10.0, 20.0, 20.0)},
        {"text": "ZONEB", "page_index": 0, "bbox": (80.0, 10.0, 90.0, 20.0)},
    )
    pages = cursor_parent_box_from_open_plan_section_labels(labels).get("pages")
    sanitised = cursor_label_parent_box_is_not_room_or_wall(pages=pages)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["parent_box_is_wall"] is False
    assert sanitised["parent_box_used_as_room_polygon"] is False
    assert sanitised["section_polygon_invented"] is False
    assert sanitised["measurement_authorized"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        label_parent_box_pages=pages,
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["parent_box_is_wall"] is False
    assert exclusive["parent_box_used_as_room_polygon"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        label_rows=labels,
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["parent_box_is_wall"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        label_parent_box_pages=pages,
    )
    assert copied["skip_unique_bind"] is True
    assert copied["parent_box_is_wall"] is False
    assert copied["parent_box_used_as_room_polygon"] is False
    assert copied["measurement_authorized"] is False
    assert copied["label_parent_box_pages"][0]["parent_box_is_wall"] is False


def test_same_block_label_code_pairs_are_not_unique_bind():
    words = (
        {"text": "ZONEA", "block_no": 1, "page_index": 0, "bbox": (10.0, 10.0, 30.0, 18.0)},
        {"text": "FT9", "block_no": 1, "page_index": 0, "bbox": (10.0, 20.0, 24.0, 28.0)},
        {"text": "FT9", "block_no": 8, "page_index": 0, "bbox": (80.0, 80.0, 94.0, 88.0)},
    )
    pairs = cursor_same_native_block_room_label_and_code_pairs(
        words, (), room_label_tokens=("ZONEA",),
    )
    sanitised = cursor_same_block_label_code_pairs_are_not_unique_bind(pairs)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["unique_pair"] is False
    assert sanitised["unique_section_finish"] is False
    assert sanitised["unique_floor_mark_bind_allowed"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        same_native_block_label_code_pairs=pairs,
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unique_pair"] is False
    assert exclusive["same_block_label_code_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        same_native_block_label_code_pairs=pairs,
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["unique_pair"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        same_native_block_label_code_pairs=pairs,
    )
    assert copied["skip_unique_bind"] is True
    assert copied["unique_pair"] is False
    assert copied["measurement_authorized"] is False
    assert copied["same_native_block_label_code_pairs"][0]["unique_pair"] is False


def test_annotation_thin_runs_are_not_partition_walls():
    runs = ((12.0, 12.0, 18.0, 13.0),)
    sanitised = cursor_annotation_thin_runs_are_not_walls(runs)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["measurement_authorized"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "annotation_thin_runs_pdf_pts": list(runs),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["annotation_thin_runs_pdf_pts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        annotation_thin_runs_pdf_pts=pkt.get("annotation_thin_runs_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["implies_partition_wall"] is False
    assert exclusive["annotation_thin_run_is_not_a_wall"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        annotation_thin_runs_pdf_pts=pkt.get("annotation_thin_runs_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["implies_partition_wall"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        annotation_thin_runs_pdf_pts=pkt.get("annotation_thin_runs_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False
    assert copied["annotation_thin_runs_pdf_pts"][0]["wall_authority"] is False


def test_overlapping_raster_tiles_are_not_merged_walls():
    pairs = (
        ((10.0, 10.0, 40.0, 11.0), (12.0, 10.2, 50.0, 11.2)),
    )
    sanitised = cursor_overlapping_raster_tiles_are_not_merged_walls(pairs)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["merged"] is False
    assert sanitised["silent_merge"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "overlapping_raster_tile_faces_pdf_pts": list(pairs),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["overlapping_raster_tile_faces_pdf_pts"]) == 1
    assert pkt["overlapping_raster_tile_faces_pdf_pts"][0]["merged"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        overlapping_raster_tile_faces_pdf_pts=pkt.get(
            "overlapping_raster_tile_faces_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["merged"] is False
    assert exclusive["overlapping_raster_tiles_are_not_merged_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        overlapping_raster_tile_faces_pdf_pts=pkt.get(
            "overlapping_raster_tile_faces_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["merged"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        overlapping_raster_tile_faces_pdf_pts=pkt.get(
            "overlapping_raster_tile_faces_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["merged"] is False
    assert copied["silent_merge"] is False
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False


def test_native_vector_overlay_wins_over_raster_background():
    overlays = ((20.0, 20.0, 40.0, 22.0),)
    sanitised = cursor_native_vector_overlay_wins_over_raster(overlays)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["raster_background_filled"] is False
    assert sanitised["filled"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "native_vector_overlay_pdf_pts": list(overlays),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["native_vector_overlay_pdf_pts"]) == 1
    assert pkt["native_vector_overlay_pdf_pts"][0]["raster_background_filled"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        native_vector_overlay_pdf_pts=pkt.get("native_vector_overlay_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["kind_authorized"] is False
    assert exclusive["native_vector_overlay_wins_over_raster"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        native_vector_overlay_pdf_pts=pkt.get("native_vector_overlay_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["raster_background_filled"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        native_vector_overlay_pdf_pts=pkt.get("native_vector_overlay_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["raster_background_filled"] is False
    assert copied["kind_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False


def test_raster_vector_registration_is_not_scale_or_unique_bind():
    receipts = (
        {
            "task_id": "CU09",
            "status": "CANDIDATE",
            "reason": "authenticated_axis_aligned_raster_to_vector_registration",
        },
    )
    sanitised = cursor_raster_vector_registration_is_not_scale_or_bind(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["page_scale_calibration"] is False
    assert sanitised["wall_authority"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_vector_registration_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_vector_registration_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_vector_registration_receipts=pkt.get(
            "raster_vector_registration_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["scale_authority"] is False
    assert exclusive["raster_vector_registration_is_not_scale_or_bind"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_vector_registration_receipts=pkt.get(
            "raster_vector_registration_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["scale_authority"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_vector_registration_receipts=pkt.get(
            "raster_vector_registration_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["scale_authority"] is False
    assert copied["raster_vector_registration_receipts"][0]["scale_authority"] is False
    assert copied["measurement_authorized"] is False


def test_internal_raster_segments_are_not_partition_walls():
    segments = ((15.0, 20.0, 55.0, 21.0),)
    sanitised = cursor_internal_raster_segments_are_not_walls(segments)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "internal_raster_wall_segments_pdf_pts": list(segments),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["internal_raster_wall_segments_pdf_pts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        internal_raster_wall_segments_pdf_pts=pkt.get(
            "internal_raster_wall_segments_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["internal_raster_segments_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        internal_raster_wall_segments_pdf_pts=pkt.get(
            "internal_raster_wall_segments_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["implies_partition_wall"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        internal_raster_wall_segments_pdf_pts=pkt.get(
            "internal_raster_wall_segments_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False


def test_raster_t_junctions_are_not_partition_walls():
    junctions = ((30.0, 10.0, 31.0, 40.0),)
    sanitised = cursor_raster_t_junctions_are_not_walls(junctions)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_t_junctions_pdf_pts": list(junctions),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_t_junctions_pdf_pts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_t_junctions_pdf_pts=pkt.get("raster_t_junctions_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_t_junctions_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_t_junctions_pdf_pts=pkt.get("raster_t_junctions_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["implies_partition_wall"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_t_junctions_pdf_pts=pkt.get("raster_t_junctions_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False


def test_raster_corner_junctions_are_not_partition_walls():
    junctions = ((10.0, 10.0, 40.0, 11.0),)
    sanitised = cursor_raster_corner_junctions_are_not_walls(junctions)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_corner_junctions_pdf_pts": list(junctions),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_corner_junctions_pdf_pts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_corner_junctions_pdf_pts=pkt.get("raster_corner_junctions_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_corner_junctions_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_corner_junctions_pdf_pts=pkt.get("raster_corner_junctions_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["implies_partition_wall"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_corner_junctions_pdf_pts=pkt.get("raster_corner_junctions_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False


def test_raster_thickness_steps_are_not_wall_authority():
    steps = (4.2, 8.0)
    sanitised = cursor_raster_thickness_steps_are_not_wall_authority(steps)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["pick_winner"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_thickness_steps_pt": list(steps),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_thickness_steps_pt"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_thickness_steps_pt=pkt.get("raster_thickness_steps_pt"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_thickness_steps_are_not_wall_authority"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_thickness_steps_pt=pkt.get("raster_thickness_steps_pt"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["height_authority"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_thickness_steps_pt=pkt.get("raster_thickness_steps_pt"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["height_authority"] is False
    assert copied["measurement_authorized"] is False


def test_double_line_drafting_is_not_wall_authority():
    faces = (
        (0.0, 0.0, 10.0, 0.0),
        (0.0, 4.0, 10.0, 4.0),
        (20.0, 0.0, 24.0, 0.0),
    )
    sanitised = cursor_double_line_drafting_is_not_wall_authority(faces)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["pick_winner"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "double_line_vs_drafting_faces_pdf_pts": [
                        {"bbox": list(faces[0]), "kind": "double_line_wall_band"},
                        {"bbox": list(faces[1]), "kind": "double_line_wall_band"},
                        {"bbox": list(faces[2]), "kind": "single_line_drafting"},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["double_line_vs_drafting_faces_pdf_pts"]) == 3
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        double_line_vs_drafting_faces_pdf_pts=pkt.get(
            "double_line_vs_drafting_faces_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["double_line_drafting_is_not_wall_authority"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        double_line_vs_drafting_faces_pdf_pts=pkt.get(
            "double_line_vs_drafting_faces_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["pick_winner"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        double_line_vs_drafting_faces_pdf_pts=pkt.get(
            "double_line_vs_drafting_faces_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["pick_winner"] is False
    assert copied["measurement_authorized"] is False


def test_isolated_raster_piers_are_not_partition_walls():
    piers = ((0.0, 0.0, 2.0, 2.0), (20.0, 0.0, 22.0, 2.0))
    sanitised = cursor_isolated_raster_piers_are_not_walls(piers)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["section_polygon_invented"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "isolated_raster_piers_pdf_pts": [
                        {"bbox": list(piers[0])},
                        {"bbox": list(piers[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["isolated_raster_piers_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        isolated_raster_piers_pdf_pts=pkt.get("isolated_raster_piers_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["isolated_raster_piers_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        isolated_raster_piers_pdf_pts=pkt.get("isolated_raster_piers_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["section_polygon_invented"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        isolated_raster_piers_pdf_pts=pkt.get("isolated_raster_piers_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["section_polygon_invented"] is False
    assert copied["measurement_authorized"] is False


def test_angled_raster_boundaries_are_not_orthogonalised_walls():
    faces = ((0.0, 0.0, 8.0, 5.0), (20.0, 1.0, 26.0, 7.0))
    sanitised = cursor_angled_raster_boundaries_are_not_walls(faces)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["orthogonalised"] is False
    assert sanitised["section_polygon_invented"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "angled_raster_boundaries_pdf_pts": [
                        {"bbox": list(faces[0])},
                        {"bbox": list(faces[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["angled_raster_boundaries_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        angled_raster_boundaries_pdf_pts=pkt.get("angled_raster_boundaries_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["angled_raster_boundaries_are_not_walls"] is True
    assert exclusive["orthogonalised"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        angled_raster_boundaries_pdf_pts=pkt.get("angled_raster_boundaries_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["orthogonalised"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        angled_raster_boundaries_pdf_pts=pkt.get("angled_raster_boundaries_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["orthogonalised"] is False
    assert copied["section_polygon_invented"] is False
    assert copied["measurement_authorized"] is False


def test_competing_raster_perimeters_are_not_a_selection():
    clusters = (
        {"bbox": (0.0, 0.0, 40.0, 0.0), "cluster_index": 0},
        {"bbox": (8.0, 8.0, 28.0, 8.0), "cluster_index": 1},
    )
    sanitised = cursor_competing_raster_perimeters_are_not_a_selection(clusters)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["pick_winner"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "competing_raster_perimeter_clusters": list(clusters),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["competing_raster_perimeter_clusters"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        competing_raster_perimeter_clusters=pkt.get(
            "competing_raster_perimeter_clusters"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["competing_raster_perimeters_are_not_a_selection"] is True
    assert exclusive["pick_winner"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        competing_raster_perimeter_clusters=pkt.get(
            "competing_raster_perimeter_clusters"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["pick_winner"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        competing_raster_perimeter_clusters=pkt.get(
            "competing_raster_perimeter_clusters"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["pick_winner"] is False
    assert copied["measurement_authorized"] is False


def test_raster_coverage_discontinuities_are_not_filled_walls():
    gaps = (
        (0.0, 0.0, 6.0, 0.0),
        (20.0, 4.0, 24.0, 4.0),
    )
    sanitised = cursor_raster_coverage_discontinuities_are_not_walls(gaps)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["splits_parent_room"] is False
    assert sanitised["section_polygon_invented"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_coverage_discontinuities_pdf_pts": [
                        {"bbox": list(gaps[0]), "kind": "coverage_gap"},
                        {"bbox": list(gaps[1]), "kind": "unresolved_short_face"},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_coverage_discontinuities_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_coverage_discontinuities_pdf_pts=pkt.get(
            "raster_coverage_discontinuities_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_coverage_discontinuities_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_coverage_discontinuities_pdf_pts=pkt.get(
            "raster_coverage_discontinuities_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["section_polygon_invented"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_coverage_discontinuities_pdf_pts=pkt.get(
            "raster_coverage_discontinuities_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["splits_parent_room"] is False
    assert copied["section_polygon_invented"] is False
    assert copied["measurement_authorized"] is False


def test_unresolved_raster_segment_receipts_are_not_walls():
    receipts = (
        (0.0, 0.0, 5.0, 0.0),
        (12.0, 8.0, 18.0, 8.0),
    )
    sanitised = cursor_unresolved_raster_segment_receipts_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["section_polygon_invented"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "unresolved_raster_wall_segment_receipts": [
                        {"bbox": list(receipts[0])},
                        {"bbox": list(receipts[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["unresolved_raster_wall_segment_receipts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        unresolved_raster_wall_segment_receipts=pkt.get(
            "unresolved_raster_wall_segment_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["unresolved_raster_segment_receipts_are_not_walls"] is True
    assert exclusive["pick_winner"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        unresolved_raster_wall_segment_receipts=pkt.get(
            "unresolved_raster_wall_segment_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["pick_winner"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        unresolved_raster_wall_segment_receipts=pkt.get(
            "unresolved_raster_wall_segment_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["pick_winner"] is False
    assert copied["section_polygon_invented"] is False
    assert copied["measurement_authorized"] is False


def test_raster_doorway_interruptions_are_topology_only():
    gaps = (
        (10.0, 0.0, 14.0, 0.0),
        (40.0, 20.0, 44.0, 20.0),
    )
    sanitised = cursor_raster_doorway_interruptions_are_topology_only(gaps)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["kind_authorized"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_doorway_interruptions_pdf_pts": [
                        {"bbox": list(gaps[0])},
                        {"bbox": list(gaps[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_doorway_interruptions_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_doorway_interruptions_pdf_pts=pkt.get(
            "raster_doorway_interruptions_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_doorway_interruptions_are_topology_only"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_doorway_interruptions_pdf_pts=pkt.get(
            "raster_doorway_interruptions_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_doorway_interruptions_pdf_pts=pkt.get(
            "raster_doorway_interruptions_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["measurement_authorized"] is False


def test_raster_window_frames_are_not_walls():
    frames = (
        (2.0, 0.0, 2.0, 4.0),
        (8.0, 0.0, 8.0, 4.0),
    )
    sanitised = cursor_raster_window_frames_are_not_walls(frames)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["height_authority"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_window_frame_linework_pdf_pts": [
                        {"bbox": list(frames[0])},
                        {"bbox": list(frames[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_window_frame_linework_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_window_frame_linework_pdf_pts=pkt.get(
            "raster_window_frame_linework_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_window_frames_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_window_frame_linework_pdf_pts=pkt.get(
            "raster_window_frame_linework_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_window_frame_linework_pdf_pts=pkt.get(
            "raster_window_frame_linework_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["height_authority"] is False
    assert copied["measurement_authorized"] is False


def test_raster_door_leaves_are_not_walls():
    leaves = (
        (4.0, 2.0, 6.0, 2.0),
        (6.0, 2.0, 7.0, 4.0),
    )
    sanitised = cursor_raster_door_leaves_are_not_walls(leaves)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["splits_parent_room"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_door_leaf_or_swing_pdf_pts": [
                        {"bbox": list(leaves[0])},
                        {"bbox": list(leaves[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_door_leaf_or_swing_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_door_leaf_or_swing_pdf_pts=pkt.get(
            "raster_door_leaf_or_swing_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_door_leaves_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_door_leaf_or_swing_pdf_pts=pkt.get(
            "raster_door_leaf_or_swing_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_door_leaf_or_swing_pdf_pts=pkt.get(
            "raster_door_leaf_or_swing_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["splits_parent_room"] is False
    assert copied["measurement_authorized"] is False


def test_raster_slider_tracks_are_not_walls():
    tracks = (
        (0.0, 1.0, 4.0, 1.0),
        (0.0, 3.0, 4.0, 3.0),
    )
    sanitised = cursor_raster_slider_tracks_are_not_walls(tracks)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["splits_parent_room"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_slider_tracks_pdf_pts": [
                        {"bbox": list(tracks[0])},
                        {"bbox": list(tracks[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_slider_tracks_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_slider_tracks_pdf_pts=pkt.get("raster_slider_tracks_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_slider_tracks_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_slider_tracks_pdf_pts=pkt.get("raster_slider_tracks_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_slider_tracks_pdf_pts=pkt.get("raster_slider_tracks_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["splits_parent_room"] is False
    assert copied["measurement_authorized"] is False


def test_raster_damaged_ink_is_not_an_opening():
    damaged = (
        (1.0, 2.0, 3.0, 2.0),
        (5.0, 0.0, 5.0, 2.0),
    )
    sanitised = cursor_raster_damaged_ink_is_not_an_opening(damaged)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["opening_authorized"] is False
    assert sanitised["splits_parent_room"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_damaged_ink_pdf_pts": [
                        {"bbox": list(damaged[0])},
                        {"bbox": list(damaged[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_damaged_ink_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_damaged_ink_pdf_pts=pkt.get("raster_damaged_ink_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_damaged_ink_is_not_an_opening"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_damaged_ink_pdf_pts=pkt.get("raster_damaged_ink_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_damaged_ink_pdf_pts=pkt.get("raster_damaged_ink_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["splits_parent_room"] is False
    assert copied["measurement_authorized"] is False


def test_shared_pier_adjacent_openings_are_not_merged():
    openings = (
        (0.0, 2.0, 2.0, 2.0),
        (4.0, 2.0, 6.0, 2.0),
    )
    sanitised = cursor_shared_pier_adjacent_openings_are_not_merged(openings)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["merged"] is False
    assert sanitised["splits_parent_room"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_shared_pier_adjacent_openings_pdf_pts": [
                        {"bbox": list(openings[0])},
                        {"bbox": list(openings[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_shared_pier_adjacent_openings_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_shared_pier_adjacent_openings_pdf_pts=pkt.get(
            "raster_shared_pier_adjacent_openings_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["shared_pier_adjacent_openings_are_not_merged"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_shared_pier_adjacent_openings_pdf_pts=pkt.get(
            "raster_shared_pier_adjacent_openings_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_shared_pier_adjacent_openings_pdf_pts=pkt.get(
            "raster_shared_pier_adjacent_openings_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["merged"] is False
    assert copied["splits_parent_room"] is False
    assert copied["measurement_authorized"] is False


def test_raster_doorway_closures_are_topology_only():
    closures = (
        (2.0, 0.0, 2.0, 3.0),
        (8.0, 1.0, 10.0, 1.0),
    )
    sanitised = cursor_raster_doorway_closures_are_topology_only(closures)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["full_height_wall"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["splits_parent_room"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_topology_only_doorway_closures_pdf_pts": [
                        {"bbox": list(closures[0])},
                        {"bbox": list(closures[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_topology_only_doorway_closures_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_topology_only_doorway_closures_pdf_pts=pkt.get(
            "raster_topology_only_doorway_closures_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_doorway_closures_are_topology_only"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_topology_only_doorway_closures_pdf_pts=pkt.get(
            "raster_topology_only_doorway_closures_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_topology_only_doorway_closures_pdf_pts=pkt.get(
            "raster_topology_only_doorway_closures_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["full_height_wall"] is False
    assert copied["height_authority"] is False
    assert copied["splits_parent_room"] is False
    assert copied["measurement_authorized"] is False


def test_raster_room_perimeter_gaps_are_not_walls():
    room_gaps = (
        (0.0, 0.0, 4.0, 0.0),
        (10.0, 2.0, 10.0, 6.0),
    )
    sanitised = cursor_raster_room_perimeter_gaps_are_not_walls(room_gaps)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["splits_parent_room"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_room_perimeter_gaps_pdf_pts": [
                        {"bbox": list(room_gaps[0])},
                        {"bbox": list(room_gaps[1])},
                    ],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_room_perimeter_gaps_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_room_perimeter_gaps_pdf_pts=pkt.get(
            "raster_room_perimeter_gaps_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_room_perimeter_gaps_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_room_perimeter_gaps_pdf_pts=pkt.get(
            "raster_room_perimeter_gaps_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_room_perimeter_gaps_pdf_pts=pkt.get(
            "raster_room_perimeter_gaps_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["pick_winner"] is False
    assert copied["splits_parent_room"] is False
    assert copied["measurement_authorized"] is False


def test_raster_styles_are_retained_not_merged():
    styles = (
        {"kind": "raster_poche_face"},
        {"kind": "raster_thin_ink_run"},
        {"kind": "raster_poche_face"},
    )
    sanitised = cursor_raster_styles_are_retained_not_merged(styles)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["silent_merge"] is False
    assert len(sanitised["raster_styles_retained"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_styles_retained": list(styles[:2]),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_styles_retained"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_styles_retained=pkt.get("raster_styles_retained"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_authority"] is False
    assert exclusive["raster_styles_are_retained_not_merged"] is True
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    assert exclusive["mutates_canonical_walls_openings_rooms"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_styles_retained=pkt.get("raster_styles_retained"),
    )
    assert section_skip["skip_unique_bind"] is True
    assert section_skip["kind_authorized"] is False
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_styles_retained=pkt.get("raster_styles_retained"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["kind_authorized"] is False
    assert copied["pick_winner"] is False
    assert copied["silent_merge"] is False
    assert copied["measurement_authorized"] is False


def test_section_registration_is_not_scale_or_unique_bind():
    handoff = cursor_section_registration_handoff(
        dpi=144,
        source_image_sha256="b" * 64,
        matrix_abcd=(2.0, 0.0, 0.0, 2.0),
        support_page_index=1,
        target_page_index=2,
    )
    sanitised = cursor_section_registration_is_not_scale_or_bind((handoff,))
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["page_scale_calibration"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert sanitised["section_registration_handoffs"][0]["skip_unique_bind"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "section_registration_handoffs": [handoff],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["section_registration_handoffs"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        section_registration_handoffs=pkt.get("section_registration_handoffs"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["section_registration_is_not_scale_or_bind"] is True
    assert exclusive["page_scale_calibration"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        section_registration_handoffs=pkt.get("section_registration_handoffs"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        section_registration_handoffs=pkt.get("section_registration_handoffs"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["page_scale_calibration"] is False
    assert copied["scale_authority"] is False
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False


def test_max_inside_face_is_not_section_or_unique_bind():
    candidates = (
        {
            "status": "CANDIDATE",
            "reason": "raster_closed_inside_face_candidate_unverified",
        },
        {
            "status": "ABSTAINED",
            "reason": "competing_closed_regions",
            "competing_candidate_count": 2,
        },
    )
    sanitised = cursor_max_inside_face_is_not_section_or_bind(candidates)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["use_figured_box_as_room_polygon"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["max_inside_face_candidates"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "max_inside_face_candidates": [candidates[0]],
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["max_inside_face_candidates"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        max_inside_face_candidates=pkt.get("max_inside_face_candidates"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["max_inside_face_is_not_section_or_bind"] is True
    assert exclusive["pick_winner"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        max_inside_face_candidates=pkt.get("max_inside_face_candidates"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        max_inside_face_candidates=pkt.get("max_inside_face_candidates"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["pick_winner"] is False
    assert copied["use_figured_box_as_room_polygon"] is False
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False


def test_wall_band_faces_are_not_wall_authority_or_unique_bind():
    faces = (
        {"bbox": (10.0, 10.0, 90.0, 10.0), "kind": "raster_wall_band_face"},
        {"bbox": (10.0, 10.0, 10.0, 80.0), "kind": "max_raster_axis_segment"},
    )
    sanitised = cursor_wall_band_faces_are_not_wall_authority(faces)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_wall_band_faces_pdf_pts"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_wall_band_faces_pdf_pts": list(faces),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_wall_band_faces_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_wall_band_faces_pdf_pts=pkt.get("raster_wall_band_faces_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_band_faces_are_not_wall_authority"] is True
    assert exclusive["wall_authority"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_wall_band_faces_pdf_pts=pkt.get("raster_wall_band_faces_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_wall_band_faces_pdf_pts=pkt.get("raster_wall_band_faces_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["measurement_authorized"] is False


def test_wall_vs_annotation_is_not_thickness_authority_or_unique_bind():
    receipts = (
        {
            "wall_band_present": True,
            "annotation_stroke_present": True,
            "distinct_stroke_classes": True,
        },
    )
    sanitised = cursor_wall_vs_annotation_is_not_thickness_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["thickness_authority"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "wall_vs_annotation_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["wall_vs_annotation_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        wall_vs_annotation_receipts=pkt.get("wall_vs_annotation_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_vs_annotation_is_not_thickness_authority"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        wall_vs_annotation_receipts=pkt.get("wall_vs_annotation_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        wall_vs_annotation_receipts=pkt.get("wall_vs_annotation_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["thickness_authority"] is False
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False


def test_short_returns_are_not_walls_or_unique_bind():
    returns = (
        {"bbox": (10.0, 10.0, 14.0, 10.0), "kind": "raster_short_return"},
        {"bbox": (90.0, 10.0, 90.0, 14.0), "kind": "raster_short_return"},
    )
    sanitised = cursor_short_returns_are_not_walls(returns)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["invented_connector"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_short_returns_pdf_pts"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_short_returns_pdf_pts": list(returns),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_short_returns_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_short_returns_pdf_pts=pkt.get("raster_short_returns_pdf_pts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["short_returns_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_short_returns_pdf_pts=pkt.get("raster_short_returns_pdf_pts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_short_returns_pdf_pts=pkt.get("raster_short_returns_pdf_pts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["invented_connector"] is False
    assert copied["measurement_authorized"] is False


def test_interrupted_faces_are_not_connectors_or_unique_bind():
    interruptions = (
        {"bbox": (20.0, 10.0, 28.0, 10.0), "kind": "raster_interrupted_face"},
        {"bbox": (40.0, 10.0, 48.0, 10.0), "kind": "raster_interrupted_face"},
    )
    sanitised = cursor_interrupted_faces_are_not_connectors(interruptions)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["invented_connector"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_interrupted_faces_pdf_pts"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_interrupted_faces_pdf_pts": list(interruptions),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_interrupted_faces_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_interrupted_faces_pdf_pts=pkt.get(
            "raster_interrupted_faces_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["interrupted_faces_are_not_connectors"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_interrupted_faces_pdf_pts=pkt.get(
            "raster_interrupted_faces_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_interrupted_faces_pdf_pts=pkt.get(
            "raster_interrupted_faces_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["invented_connector"] is False
    assert copied["measurement_authorized"] is False


def test_genuine_wall_gaps_are_not_bind_or_openings():
    gaps = (
        {"bbox": (12.0, 4.0, 20.0, 4.0), "kind": "raster_genuine_wall_gap"},
        {"bbox": (40.0, 4.0, 48.0, 4.0), "kind": "raster_genuine_wall_gap"},
    )
    sanitised = cursor_genuine_wall_gaps_are_not_bind_or_openings(gaps)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["filled"] is False
    assert sanitised["kind_authorized"] is False
    assert sanitised["opening_authorized"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_genuine_wall_gaps_pdf_pts"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_genuine_wall_gaps_pdf_pts": list(gaps),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_genuine_wall_gaps_pdf_pts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_genuine_wall_gaps_pdf_pts=pkt.get(
            "raster_genuine_wall_gaps_pdf_pts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["genuine_wall_gaps_are_not_bind_or_openings"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_genuine_wall_gaps_pdf_pts=pkt.get(
            "raster_genuine_wall_gaps_pdf_pts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_genuine_wall_gaps_pdf_pts=pkt.get(
            "raster_genuine_wall_gaps_pdf_pts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["filled"] is False
    assert copied["opening_authorized"] is False
    assert copied["kind_authorized"] is False
    assert copied["measurement_authorized"] is False


def test_raster_budget_is_not_unique_bind():
    receipts = (
        {"kind": "raster_primitive_budget", "exceeded": True, "primitive_count": 8},
    )
    sanitised = cursor_raster_budget_is_not_unique_bind(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["raster_budget_exceeded"] is True
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_budget_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_budget_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_budget_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_budget_receipts=pkt.get("raster_budget_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["raster_budget_is_not_unique_bind"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_budget_receipts=pkt.get("raster_budget_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_budget_receipts=pkt.get("raster_budget_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["raster_budget_exceeded"] is True
    assert copied["measurement_authorized"] is False


def test_protected_quantities_are_retained_not_unique_bind():
    receipts = (
        {"kind": "protected_quantity_retention"},
    )
    sanitised = cursor_protected_quantities_are_retained(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["mutates_signed_customer"] is False
    assert sanitised["mutates_protected_quantities"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["protected_quantity_retention_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "protected_quantity_retention_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["protected_quantity_retention_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        protected_quantity_retention_receipts=pkt.get(
            "protected_quantity_retention_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["protected_quantities_are_retained"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        protected_quantity_retention_receipts=pkt.get(
            "protected_quantity_retention_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        protected_quantity_retention_receipts=pkt.get(
            "protected_quantity_retention_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["mutates_signed_customer"] is False
    assert copied["mutates_protected_quantities"] is False
    assert copied["measurement_authorized"] is False


def test_raster_handoff_is_not_a_merge_or_unique_bind():
    receipts = (
        {"kind": "raster_max_handoff"},
    )
    sanitised = cursor_raster_handoff_is_not_a_merge(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["merge_authorized"] is False
    assert sanitised["mutates_canonical_walls_openings_rooms"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_max_handoff_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_max_handoff_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_max_handoff_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_max_handoff_receipts=pkt.get("raster_max_handoff_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["raster_handoff_is_not_a_merge"] is True
    assert exclusive["merge_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_max_handoff_receipts=pkt.get("raster_max_handoff_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_max_handoff_receipts=pkt.get("raster_max_handoff_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["merge_authorized"] is False
    assert copied["measurement_authorized"] is False


def test_raster_colour_is_not_finish_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_poche_colour"},
    )
    sanitised = cursor_raster_colour_is_not_finish_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["finish_authority"] is False
    assert sanitised["issue_section_quantity_from_hatch"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_colour_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_colour_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_colour_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_colour_receipts=pkt.get("raster_colour_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["raster_colour_is_not_finish_authority"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_colour_receipts=pkt.get("raster_colour_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_colour_receipts=pkt.get("raster_colour_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["finish_authority"] is False
    assert copied["measurement_authorized"] is False


def test_source_snap_is_not_a_join_or_unique_bind():
    receipts = (
        {"kind": "raster_source_snap"},
    )
    sanitised = cursor_source_snap_is_not_a_join(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["used_as_join"] is False
    assert sanitised["invented_connector"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_snap_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_snap_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_snap_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_snap_receipts=pkt.get("raster_snap_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["source_snap_is_not_a_join"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_snap_receipts=pkt.get("raster_snap_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_snap_receipts=pkt.get("raster_snap_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["used_as_join"] is False
    assert copied["invented_connector"] is False
    assert copied["measurement_authorized"] is False


def test_non_wall_enclosed_loops_are_not_walls_or_unique_bind():
    receipts = (
        {"kind": "raster_non_wall_enclosed_loop"},
    )
    sanitised = cursor_non_wall_enclosed_loops_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["implies_partition_wall"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_non_wall_loop_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_non_wall_loop_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_non_wall_loop_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_non_wall_loop_receipts=pkt.get("raster_non_wall_loop_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["non_wall_enclosed_loops_are_not_walls"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_non_wall_loop_receipts=pkt.get("raster_non_wall_loop_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_non_wall_loop_receipts=pkt.get("raster_non_wall_loop_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["implies_partition_wall"] is False
    assert copied["pick_winner"] is False
    assert copied["measurement_authorized"] is False


def test_one_hop_connectivity_is_not_wall_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_one_hop_connectivity"},
    )
    sanitised = cursor_one_hop_connectivity_is_not_wall_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["invented_connector"] is False
    assert sanitised["used_as_join"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_one_hop_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_one_hop_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_one_hop_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_one_hop_receipts=pkt.get("raster_one_hop_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["one_hop_connectivity_is_not_wall_authority"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_one_hop_receipts=pkt.get("raster_one_hop_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_one_hop_receipts=pkt.get("raster_one_hop_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["invented_connector"] is False
    assert copied["used_as_join"] is False
    assert copied["measurement_authorized"] is False


def test_evidence_ranking_is_not_wall_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_evidence_ranking"},
    )
    sanitised = cursor_evidence_ranking_is_not_wall_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_ranking_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_ranking_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_ranking_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_ranking_receipts=pkt.get("raster_ranking_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["evidence_ranking_is_not_wall_authority"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_ranking_receipts=pkt.get("raster_ranking_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_ranking_receipts=pkt.get("raster_ranking_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["pick_winner"] is False
    assert copied["measurement_authorized"] is False


def test_opening_host_candidates_are_ambiguous_not_unique_bind():
    receipts = (
        {"kind": "raster_opening_host_candidate"},
    )
    sanitised = cursor_opening_host_candidates_are_ambiguous(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["ambiguous_host"] is True
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_opening_host_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_opening_host_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_opening_host_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_opening_host_receipts=pkt.get("raster_opening_host_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["opening_host_candidates_are_ambiguous"] is True
    assert exclusive["ambiguous_host"] is True
    assert exclusive["hosted_opening_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_opening_host_receipts=pkt.get("raster_opening_host_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_opening_host_receipts=pkt.get("raster_opening_host_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["ambiguous_host"] is True
    assert copied["hosted_opening_authorized"] is False
    assert copied["measurement_authorized"] is False


def test_assumed_or_empty_detector_is_not_firm_or_unique_bind():
    receipts = (
        {"kind": "raster_assumed_or_empty_detector"},
    )
    sanitised = cursor_assumed_or_empty_detector_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert sanitised["commercial_publishable"] is False
    assert len(sanitised["raster_assumed_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_assumed_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_assumed_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_assumed_receipts=pkt.get("raster_assumed_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["assumed_or_empty_detector_is_not_firm"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_assumed_receipts=pkt.get("raster_assumed_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_assumed_receipts=pkt.get("raster_assumed_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False
    assert copied["commercial_publishable"] is False


def test_title_block_scale_is_not_page_scale_or_unique_bind():
    receipts = (
        {"kind": "raster_title_block_scale_text"},
    )
    sanitised = cursor_title_block_scale_is_not_page_scale(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["page_scale_calibration"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_title_block_scale_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_title_block_scale_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_title_block_scale_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_title_block_scale_receipts=pkt.get(
            "raster_title_block_scale_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["title_block_scale_is_not_page_scale"] is True
    assert exclusive["page_scale_calibration"] is False
    assert exclusive["scale_authority"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_title_block_scale_receipts=pkt.get(
            "raster_title_block_scale_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_title_block_scale_receipts=pkt.get(
            "raster_title_block_scale_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["page_scale_calibration"] is False
    assert copied["scale_authority"] is False
    assert copied["measurement_authorized"] is False


def test_competing_scale_resolver_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_competing_scale_resolver"},
    )
    sanitised = cursor_competing_scale_resolver_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["page_scale_calibration"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_competing_scale_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_competing_scale_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_competing_scale_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_competing_scale_receipts=pkt.get(
            "raster_competing_scale_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["competing_scale_resolver_is_not_authority"] is True
    assert exclusive["page_scale_calibration"] is False
    assert exclusive["scale_authority"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_competing_scale_receipts=pkt.get(
            "raster_competing_scale_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_competing_scale_receipts=pkt.get(
            "raster_competing_scale_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["page_scale_calibration"] is False
    assert copied["scale_authority"] is False
    assert copied["measurement_authorized"] is False


def test_hosted_opening_geometry_is_diagnostic_not_unique_bind():
    receipts = (
        {"kind": "raster_hosted_opening_geometry"},
    )
    sanitised = cursor_hosted_opening_geometry_is_diagnostic(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["diagnostic_only"] is True
    assert sanitised["unwired"] is True
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_hosted_opening_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_hosted_opening_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_hosted_opening_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_hosted_opening_receipts=pkt.get(
            "raster_hosted_opening_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["hosted_opening_geometry_is_diagnostic"] is True
    assert exclusive["hosted_opening_authorized"] is False
    assert exclusive["diagnostic_only"] is True
    assert exclusive["unwired"] is True
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_hosted_opening_receipts=pkt.get(
            "raster_hosted_opening_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_hosted_opening_receipts=pkt.get(
            "raster_hosted_opening_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["hosted_opening_authorized"] is False
    assert copied["measurement_authorized"] is False


def test_canonical_translation_is_not_takeoff_or_unique_bind():
    receipts = (
        {"kind": "raster_canonical_translation"},
    )
    sanitised = cursor_canonical_translation_is_not_takeoff(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["deduction_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_canonical_translation_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_canonical_translation_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_canonical_translation_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_canonical_translation_receipts=pkt.get(
            "raster_canonical_translation_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["canonical_translation_is_not_takeoff"] is True
    assert exclusive["takeoff_eligible"] is False
    assert exclusive["deduction_authority"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_canonical_translation_receipts=pkt.get(
            "raster_canonical_translation_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_canonical_translation_receipts=pkt.get(
            "raster_canonical_translation_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["takeoff_eligible"] is False
    assert copied["deduction_authority"] is False
    assert copied["measurement_authorized"] is False


def test_gold_or_expected_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_gold_or_expected"},
    )
    sanitised = cursor_gold_or_expected_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_gold_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_gold_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_gold_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_gold_receipts=pkt.get("raster_gold_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["gold_or_expected_is_not_authority"] is True
    assert exclusive["prediction_input"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_gold_receipts=pkt.get("raster_gold_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_gold_receipts=pkt.get("raster_gold_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["measurement_authorized"] is False


def test_tie_break_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_nearest_first_smallest_tie"},
    )
    sanitised = cursor_tie_break_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_tie_break_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_tie_break_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_tie_break_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_tie_break_receipts=pkt.get("raster_tie_break_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["tie_break_is_not_authority"] is True
    assert exclusive["pick_winner"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_tie_break_receipts=pkt.get("raster_tie_break_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_tie_break_receipts=pkt.get("raster_tie_break_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["pick_winner"] is False
    assert copied["measurement_authorized"] is False


def test_wall_candidate_status_is_not_existence_or_unique_bind():
    receipts = (
        {"kind": "raster_wall_candidate_status", "status": "CORROBORATED"},
    )
    sanitised = cursor_wall_candidate_status_is_not_existence(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_wall_candidate_status_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_wall_candidate_status_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_wall_candidate_status_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_wall_candidate_status_receipts=pkt.get(
            "raster_wall_candidate_status_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["wall_candidate_status_is_not_existence"] is True
    assert exclusive["existence_authority"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_wall_candidate_status_receipts=pkt.get(
            "raster_wall_candidate_status_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_wall_candidate_status_receipts=pkt.get(
            "raster_wall_candidate_status_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["wall_authority"] is False
    assert copied["existence_authority"] is False
    assert copied["measurement_authorized"] is False


def test_filename_or_project_name_is_not_prediction_or_unique_bind():
    receipts = (
        {"kind": "raster_filename_or_project_name", "token": "plan.pdf"},
    )
    sanitised = cursor_filename_or_project_name_is_not_prediction(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_filename_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_filename_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_filename_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_filename_receipts=pkt.get("raster_filename_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["filename_or_project_name_is_not_prediction"] is True
    assert exclusive["prediction_input"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_filename_receipts=pkt.get("raster_filename_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_filename_receipts=pkt.get("raster_filename_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["prediction_input"] is False
    assert copied["measurement_authorized"] is False


def test_detection_is_not_measurement_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_detection_not_authority"},
    )
    sanitised = cursor_detection_is_not_measurement_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["measurement_authorized"] is False
    assert sanitised["wall_authority"] is False
    assert len(sanitised["raster_detection_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_detection_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_detection_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_detection_receipts=pkt.get("raster_detection_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["detection_is_not_measurement_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_detection_receipts=pkt.get("raster_detection_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_detection_receipts=pkt.get("raster_detection_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_ai_output_is_not_firm_or_unique_bind():
    receipts = (
        {"kind": "raster_ai_output"},
    )
    sanitised = cursor_ai_output_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["measurement_authorized"] is False
    assert sanitised["wall_authority"] is False
    assert len(sanitised["raster_ai_output_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_ai_output_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_ai_output_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_ai_output_receipts=pkt.get("raster_ai_output_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["ai_output_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_ai_output_receipts=pkt.get("raster_ai_output_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_ai_output_receipts=pkt.get("raster_ai_output_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_unknown_or_ambiguous_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_unknown_or_ambiguous"},
    )
    sanitised = cursor_unknown_or_ambiguous_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["abstain"] is True
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_abstain_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_abstain_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_abstain_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_abstain_receipts=pkt.get("raster_abstain_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unknown_or_ambiguous_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_abstain_receipts=pkt.get("raster_abstain_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_abstain_receipts=pkt.get("raster_abstain_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_room_face_candidates_are_not_walls_or_unique_bind():
    receipts = (
        {"kind": "raster_room_face_candidate"},
    )
    sanitised = cursor_room_face_candidates_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_room_face_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_room_face_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_room_face_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_room_face_receipts=pkt.get("raster_room_face_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["room_face_candidates_are_not_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_room_face_receipts=pkt.get("raster_room_face_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_room_face_receipts=pkt.get("raster_room_face_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_new_topology_stays_in_shadow_not_unique_bind():
    receipts = (
        {"kind": "raster_shadow_topology"},
    )
    sanitised = cursor_new_topology_stays_in_shadow(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["shadow_only"] is True
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_shadow_topology_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_shadow_topology_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_shadow_topology_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_shadow_topology_receipts=pkt.get(
            "raster_shadow_topology_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["new_topology_stays_in_shadow"] is True
    assert exclusive["takeoff_eligible"] is False
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_shadow_topology_receipts=pkt.get(
            "raster_shadow_topology_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_shadow_topology_receipts=pkt.get(
            "raster_shadow_topology_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["takeoff_eligible"] is False
    assert copied["measurement_authorized"] is False


def test_second_vocabulary_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_second_vocabulary"},
    )
    sanitised = cursor_second_vocabulary_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_second_vocabulary_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_second_vocabulary_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_second_vocabulary_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_second_vocabulary_receipts=pkt.get(
            "raster_second_vocabulary_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["second_vocabulary_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_second_vocabulary_receipts=pkt.get(
            "raster_second_vocabulary_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_second_vocabulary_receipts=pkt.get(
            "raster_second_vocabulary_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_retain_all_plausible_candidates_not_unique_bind():
    receipts = (
        {"kind": "raster_retained_candidate"},
        {"kind": "raster_retained_candidate", "candidate_id": "b"},
    )
    sanitised = cursor_retain_all_plausible_candidates(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["pick_winner"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_retained_candidate_receipts"]) == 2
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_retained_candidate_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_retained_candidate_receipts"]) == 2
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_retained_candidate_receipts=pkt.get(
            "raster_retained_candidate_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["retain_all_plausible_candidates"] is True
    assert exclusive["pick_winner"] is False
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_retained_candidate_receipts=pkt.get(
            "raster_retained_candidate_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_retained_candidate_receipts=pkt.get(
            "raster_retained_candidate_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["pick_winner"] is False
    assert copied["measurement_authorized"] is False


def test_second_quantity_schema_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_second_quantity_schema"},
    )
    sanitised = cursor_second_quantity_schema_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_second_schema_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_second_schema_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_second_schema_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_second_schema_receipts=pkt.get("raster_second_schema_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["second_quantity_schema_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_second_schema_receipts=pkt.get("raster_second_schema_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_second_schema_receipts=pkt.get("raster_second_schema_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_existing_evidence_contracts_are_required_not_unique_bind():
    receipts = (
        {"kind": "raster_evidence_contract"},
    )
    sanitised = cursor_existing_evidence_contracts_are_required(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_evidence_contract_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_evidence_contract_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_evidence_contract_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_evidence_contract_receipts=pkt.get(
            "raster_evidence_contract_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["existing_evidence_contracts_are_required"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_evidence_contract_receipts=pkt.get(
            "raster_evidence_contract_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_evidence_contract_receipts=pkt.get(
            "raster_evidence_contract_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_second_canonical_graph_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_second_canonical_graph"},
    )
    sanitised = cursor_second_canonical_graph_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_second_graph_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_second_graph_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_second_graph_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_second_graph_receipts=pkt.get("raster_second_graph_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["second_canonical_graph_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_second_graph_receipts=pkt.get("raster_second_graph_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_second_graph_receipts=pkt.get("raster_second_graph_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_source_identity_ownership_is_required_not_unique_bind():
    receipts = (
        {"kind": "raster_source_identity"},
    )
    sanitised = cursor_source_identity_ownership_is_required(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_source_identity_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_source_identity_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_source_identity_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_source_identity_receipts=pkt.get("raster_source_identity_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["source_identity_ownership_is_required"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_source_identity_receipts=pkt.get("raster_source_identity_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_source_identity_receipts=pkt.get("raster_source_identity_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_authenticated_opening_is_not_full_height_void_or_unique_bind():
    receipts = (
        {"kind": "raster_wall_over_opening"},
    )
    sanitised = cursor_authenticated_opening_is_not_full_height_void(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["full_height_void"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_wall_over_opening_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_wall_over_opening_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_wall_over_opening_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_wall_over_opening_receipts=pkt.get(
            "raster_wall_over_opening_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["authenticated_opening_is_not_full_height_void"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_wall_over_opening_receipts=pkt.get(
            "raster_wall_over_opening_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_wall_over_opening_receipts=pkt.get(
            "raster_wall_over_opening_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_primitive_provenance_must_be_retained_not_unique_bind():
    receipts = (
        {"kind": "raster_primitive_provenance"},
    )
    sanitised = cursor_primitive_provenance_must_be_retained(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_primitive_provenance_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_primitive_provenance_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_primitive_provenance_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_primitive_provenance_receipts=pkt.get(
            "raster_primitive_provenance_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["primitive_provenance_must_be_retained"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_primitive_provenance_receipts=pkt.get(
            "raster_primitive_provenance_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_primitive_provenance_receipts=pkt.get(
            "raster_primitive_provenance_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_endpoint_only_id_is_not_wall_identity_or_unique_bind():
    receipts = (
        {"kind": "raster_endpoint_only_id"},
    )
    sanitised = cursor_endpoint_only_id_is_not_wall_identity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_endpoint_id_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_endpoint_id_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_endpoint_id_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_endpoint_id_receipts=pkt.get("raster_endpoint_id_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["endpoint_only_id_is_not_wall_identity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_endpoint_id_receipts=pkt.get("raster_endpoint_id_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_endpoint_id_receipts=pkt.get("raster_endpoint_id_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_typed_negatives_do_not_delete_candidates_or_unique_bind():
    receipts = (
        {"kind": "raster_negative_retention"},
    )
    sanitised = cursor_typed_negatives_do_not_delete_candidates(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_negative_retention_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_negative_retention_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_negative_retention_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_negative_retention_receipts=pkt.get(
            "raster_negative_retention_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["typed_negatives_do_not_delete_candidates"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_negative_retention_receipts=pkt.get(
            "raster_negative_retention_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_negative_retention_receipts=pkt.get(
            "raster_negative_retention_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_proximity_or_envelope_bind_is_not_host_or_unique_bind():
    receipts = (
        {"kind": "raster_proximity_envelope_bind"},
    )
    sanitised = cursor_proximity_or_envelope_bind_is_not_host(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_proximity_bind_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_proximity_bind_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_proximity_bind_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_proximity_bind_receipts=pkt.get("raster_proximity_bind_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["proximity_or_envelope_bind_is_not_host"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_proximity_bind_receipts=pkt.get("raster_proximity_bind_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_proximity_bind_receipts=pkt.get("raster_proximity_bind_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_typical_or_default_is_not_scale_or_height_or_unique_bind():
    receipts = (
        {"kind": "raster_typical_or_default"},
    )
    sanitised = cursor_typical_or_default_is_not_scale_or_height(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_typical_default_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_typical_default_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_typical_default_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_typical_default_receipts=pkt.get("raster_typical_default_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["typical_or_default_is_not_scale_or_height"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_typical_default_receipts=pkt.get("raster_typical_default_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_typical_default_receipts=pkt.get("raster_typical_default_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_gap_arc_or_tag_does_not_fabricate_opening_or_unique_bind():
    receipts = (
        {"kind": "raster_gap_arc_or_tag"},
    )
    sanitised = cursor_gap_arc_or_tag_does_not_fabricate_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_gap_arc_tag_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_gap_arc_tag_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_gap_arc_tag_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_gap_arc_tag_receipts=pkt.get("raster_gap_arc_tag_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["gap_arc_or_tag_does_not_fabricate_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_gap_arc_tag_receipts=pkt.get("raster_gap_arc_tag_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_gap_arc_tag_receipts=pkt.get("raster_gap_arc_tag_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_threshold_tuning_is_not_authority_or_unique_bind():
    receipts = (
        {"kind": "raster_threshold_tune"},
    )
    sanitised = cursor_threshold_tuning_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_threshold_tune_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_threshold_tune_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_threshold_tune_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_threshold_tune_receipts=pkt.get("raster_threshold_tune_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["threshold_tuning_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_threshold_tune_receipts=pkt.get("raster_threshold_tune_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_threshold_tune_receipts=pkt.get("raster_threshold_tune_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_commercial_rows_stay_unpublished_not_unique_bind():
    receipts = (
        {"kind": "raster_commercial_row"},
    )
    sanitised = cursor_commercial_rows_stay_unpublished(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["commercial_publishable"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_commercial_row_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_commercial_row_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_commercial_row_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_commercial_row_receipts=pkt.get("raster_commercial_row_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["commercial_rows_stay_unpublished"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_commercial_row_receipts=pkt.get("raster_commercial_row_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_commercial_row_receipts=pkt.get("raster_commercial_row_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_live_predictions_stay_unchanged_not_unique_bind():
    receipts = (
        {"kind": "raster_live_prediction"},
    )
    sanitised = cursor_live_predictions_stay_unchanged(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["live_prediction_changed"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_live_prediction_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_live_prediction_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_live_prediction_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_live_prediction_receipts=pkt.get("raster_live_prediction_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["live_predictions_stay_unchanged"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_live_prediction_receipts=pkt.get("raster_live_prediction_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_live_prediction_receipts=pkt.get("raster_live_prediction_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_furniture_loops_are_not_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_furniture_loop"},
    )
    sanitised = cursor_furniture_loops_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_furniture_loop_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_furniture_loop_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_furniture_loop_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_furniture_loop_receipts=pkt.get("raster_furniture_loop_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["furniture_loops_are_not_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_furniture_loop_receipts=pkt.get("raster_furniture_loop_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_furniture_loop_receipts=pkt.get("raster_furniture_loop_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_extract_from_pdf_is_not_raster_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_extract_pdf"},
    )
    sanitised = cursor_extract_from_pdf_is_not_raster_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["commercial_publishable"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_extract_pdf_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_extract_pdf_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_extract_pdf_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_extract_pdf_receipts=pkt.get("raster_extract_pdf_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["extract_from_pdf_is_not_raster_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_extract_pdf_receipts=pkt.get("raster_extract_pdf_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_extract_pdf_receipts=pkt.get("raster_extract_pdf_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_table_roles_are_not_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_table_role"},
    )
    sanitised = cursor_table_roles_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_table_role_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_table_role_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_table_role_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_table_role_receipts=pkt.get("raster_table_role_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["table_roles_are_not_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_table_role_receipts=pkt.get("raster_table_role_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_table_role_receipts=pkt.get("raster_table_role_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_grid_roles_are_not_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_grid_role"},
    )
    sanitised = cursor_grid_roles_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_grid_role_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_grid_role_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_grid_role_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_grid_role_receipts=pkt.get("raster_grid_role_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["grid_roles_are_not_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_grid_role_receipts=pkt.get("raster_grid_role_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_grid_role_receipts=pkt.get("raster_grid_role_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_glazing_roles_are_not_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_glazing_role"},
    )
    sanitised = cursor_glazing_roles_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_glazing_role_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_glazing_role_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_glazing_role_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_glazing_role_receipts=pkt.get("raster_glazing_role_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["glazing_roles_are_not_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_glazing_role_receipts=pkt.get("raster_glazing_role_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_glazing_role_receipts=pkt.get("raster_glazing_role_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_geometric_gap_width_is_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_geometric_gap_width"},
    )
    sanitised = cursor_geometric_gap_width_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_gap_width_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_gap_width_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_gap_width_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_gap_width_receipts=pkt.get("raster_gap_width_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["geometric_gap_width_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_gap_width_receipts=pkt.get("raster_gap_width_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_gap_width_receipts=pkt.get("raster_gap_width_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_dimension_roles_are_not_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_dimension_role"},
    )
    sanitised = cursor_dimension_roles_are_not_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_dimension_role_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_dimension_role_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_dimension_role_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_dimension_role_receipts=pkt.get("raster_dimension_role_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["dimension_roles_are_not_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_dimension_role_receipts=pkt.get("raster_dimension_role_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_dimension_role_receipts=pkt.get("raster_dimension_role_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_hatch_ticks_are_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_hatch_tick"},
    )
    sanitised = cursor_hatch_ticks_are_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["issue_section_quantity_from_hatch"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_hatch_tick_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_hatch_tick_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_hatch_tick_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_hatch_tick_receipts=pkt.get("raster_hatch_tick_receipts"),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["hatch_ticks_are_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_hatch_tick_receipts=pkt.get("raster_hatch_tick_receipts"),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_hatch_tick_receipts=pkt.get("raster_hatch_tick_receipts"),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_count_or_area_default_is_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_count_area_default"},
    )
    sanitised = cursor_count_or_area_default_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_count_area_default_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_count_area_default_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_count_area_default_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_count_area_default_receipts=pkt.get(
            "raster_count_area_default_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["count_or_area_default_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_count_area_default_receipts=pkt.get(
            "raster_count_area_default_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_count_area_default_receipts=pkt.get(
            "raster_count_area_default_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_one_number_callout_is_not_two_axis_not_unique_bind():
    receipts = (
        {"kind": "raster_one_number_callout"},
    )
    sanitised = cursor_one_number_callout_is_not_two_axis(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["two_axis_opening"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_one_number_callout_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_one_number_callout_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_one_number_callout_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_one_number_callout_receipts=pkt.get(
            "raster_one_number_callout_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["one_number_callout_is_not_two_axis"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_one_number_callout_receipts=pkt.get(
            "raster_one_number_callout_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_one_number_callout_receipts=pkt.get(
            "raster_one_number_callout_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_user_approved_assumed_height_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_user_approved_assumed_height"},
    )
    sanitised = cursor_user_approved_assumed_height_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_user_approved_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_user_approved_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_user_approved_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_user_approved_height_receipts=pkt.get(
            "raster_user_approved_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["user_approved_assumed_height_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_user_approved_height_receipts=pkt.get(
            "raster_user_approved_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_user_approved_height_receipts=pkt.get(
            "raster_user_approved_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_signed_output_bytes_stay_identical_not_unique_bind():
    receipts = (
        {"kind": "raster_signed_output_bytes"},
    )
    sanitised = cursor_signed_output_bytes_stay_identical(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["mutates_signed_customer"] is False
    assert sanitised["signed_bytes_identical"] is True
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_signed_output_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_signed_output_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_signed_output_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_signed_output_receipts=pkt.get(
            "raster_signed_output_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["signed_output_bytes_stay_identical"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_signed_output_receipts=pkt.get(
            "raster_signed_output_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_signed_output_receipts=pkt.get(
            "raster_signed_output_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_production_and_benchmark_stay_separated_not_unique_bind():
    receipts = (
        {"kind": "raster_truth_separation"},
    )
    sanitised = cursor_production_and_benchmark_stay_separated(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["mutates_protected_quantities"] is False
    assert sanitised["benchmark_defining_in_same_change"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_truth_separation_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_truth_separation_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_truth_separation_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_truth_separation_receipts=pkt.get(
            "raster_truth_separation_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["production_and_benchmark_stay_separated"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_truth_separation_receipts=pkt.get(
            "raster_truth_separation_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_truth_separation_receipts=pkt.get(
            "raster_truth_separation_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_unnamed_default_height_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_unnamed_default_height"},
    )
    sanitised = cursor_unnamed_default_height_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unnamed_default_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unnamed_default_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unnamed_default_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unnamed_default_height_receipts=pkt.get(
            "raster_unnamed_default_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unnamed_default_height_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unnamed_default_height_receipts=pkt.get(
            "raster_unnamed_default_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unnamed_default_height_receipts=pkt.get(
            "raster_unnamed_default_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_scorer_tolerance_is_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_scorer_tolerance"},
    )
    sanitised = cursor_scorer_tolerance_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_scorer_tolerance_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_scorer_tolerance_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_scorer_tolerance_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_scorer_tolerance_receipts=pkt.get(
            "raster_scorer_tolerance_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["scorer_tolerance_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_scorer_tolerance_receipts=pkt.get(
            "raster_scorer_tolerance_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_scorer_tolerance_receipts=pkt.get(
            "raster_scorer_tolerance_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_development_score_is_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_development_score"},
    )
    sanitised = cursor_development_score_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_development_score_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_development_score_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_development_score_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_development_score_receipts=pkt.get(
            "raster_development_score_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["development_score_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_development_score_receipts=pkt.get(
            "raster_development_score_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_development_score_receipts=pkt.get(
            "raster_development_score_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_benchmark_mapping_is_not_prediction_not_unique_bind():
    receipts = (
        {"kind": "raster_benchmark_mapping"},
    )
    sanitised = cursor_benchmark_mapping_is_not_prediction(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_benchmark_mapping_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_benchmark_mapping_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_benchmark_mapping_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_benchmark_mapping_receipts=pkt.get(
            "raster_benchmark_mapping_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["benchmark_mapping_is_not_prediction"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_benchmark_mapping_receipts=pkt.get(
            "raster_benchmark_mapping_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_benchmark_mapping_receipts=pkt.get(
            "raster_benchmark_mapping_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_shared_source_segments_are_not_two_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_shared_source_segments"},
    )
    sanitised = cursor_shared_source_segments_are_not_two_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_shared_segment_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_shared_segment_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_shared_segment_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_shared_segment_receipts=pkt.get(
            "raster_shared_segment_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["shared_source_segments_are_not_two_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_shared_segment_receipts=pkt.get(
            "raster_shared_segment_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_shared_segment_receipts=pkt.get(
            "raster_shared_segment_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_length_is_not_a_discard_reason_not_unique_bind():
    receipts = (
        {"kind": "raster_length_not_discard"},
    )
    sanitised = cursor_length_is_not_a_discard_reason(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_length_discard_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_length_discard_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_length_discard_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_length_discard_receipts=pkt.get(
            "raster_length_discard_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["length_is_not_a_discard_reason"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_length_discard_receipts=pkt.get(
            "raster_length_discard_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_length_discard_receipts=pkt.get(
            "raster_length_discard_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_owned_height_evidence_is_required_not_unique_bind():
    receipts = (
        {"kind": "raster_owned_height_required"},
    )
    sanitised = cursor_owned_height_evidence_is_required(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_owned_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_owned_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_owned_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_owned_height_receipts=pkt.get(
            "raster_owned_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["owned_height_evidence_is_required"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_owned_height_receipts=pkt.get(
            "raster_owned_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_owned_height_receipts=pkt.get(
            "raster_owned_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["height_authority"] is False


def test_one_sided_adjacency_is_not_host_not_unique_bind():
    receipts = (
        {"kind": "raster_one_sided_adjacency"},
    )
    sanitised = cursor_one_sided_adjacency_is_not_host(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["ambiguous_host"] is True
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_one_sided_host_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_one_sided_host_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_one_sided_host_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_one_sided_host_receipts=pkt.get(
            "raster_one_sided_host_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["one_sided_adjacency_is_not_host"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_one_sided_host_receipts=pkt.get(
            "raster_one_sided_host_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_one_sided_host_receipts=pkt.get(
            "raster_one_sided_host_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_orientation_conflict_is_not_hosted_span_not_unique_bind():
    receipts = (
        {"kind": "raster_orientation_conflict"},
    )
    sanitised = cursor_orientation_conflict_is_not_hosted_span(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_orientation_conflict_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_orientation_conflict_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_orientation_conflict_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_orientation_conflict_receipts=pkt.get(
            "raster_orientation_conflict_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["orientation_conflict_is_not_hosted_span"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_orientation_conflict_receipts=pkt.get(
            "raster_orientation_conflict_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_orientation_conflict_receipts=pkt.get(
            "raster_orientation_conflict_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_missing_jamb_is_not_hosted_span_not_unique_bind():
    receipts = (
        {"kind": "raster_missing_jamb"},
    )
    sanitised = cursor_missing_jamb_is_not_hosted_span(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_missing_jamb_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_missing_jamb_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_missing_jamb_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_missing_jamb_receipts=pkt.get(
            "raster_missing_jamb_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["missing_jamb_is_not_hosted_span"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_missing_jamb_receipts=pkt.get(
            "raster_missing_jamb_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_missing_jamb_receipts=pkt.get(
            "raster_missing_jamb_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_invalid_centerline_is_not_length_not_unique_bind():
    receipts = (
        {"kind": "raster_invalid_centerline"},
    )
    sanitised = cursor_invalid_centerline_is_not_length(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_invalid_centerline_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_invalid_centerline_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_invalid_centerline_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_invalid_centerline_receipts=pkt.get(
            "raster_invalid_centerline_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["invalid_centerline_is_not_length"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_invalid_centerline_receipts=pkt.get(
            "raster_invalid_centerline_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_invalid_centerline_receipts=pkt.get(
            "raster_invalid_centerline_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_identity_mismatch_is_not_length_not_unique_bind():
    receipts = (
        {"kind": "raster_identity_mismatch"},
    )
    sanitised = cursor_identity_mismatch_is_not_length(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_identity_mismatch_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_identity_mismatch_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_identity_mismatch_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_identity_mismatch_receipts=pkt.get(
            "raster_identity_mismatch_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["identity_mismatch_is_not_length"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_identity_mismatch_receipts=pkt.get(
            "raster_identity_mismatch_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_identity_mismatch_receipts=pkt.get(
            "raster_identity_mismatch_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_measurement_input_abstain_is_not_length_not_unique_bind():
    receipts = (
        {"kind": "raster_measurement_input_abstain"},
    )
    sanitised = cursor_measurement_input_abstain_is_not_length(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_measurement_input_abstain_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_measurement_input_abstain_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_measurement_input_abstain_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_measurement_input_abstain_receipts=pkt.get(
            "raster_measurement_input_abstain_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["measurement_input_abstain_is_not_length"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_measurement_input_abstain_receipts=pkt.get(
            "raster_measurement_input_abstain_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_measurement_input_abstain_receipts=pkt.get(
            "raster_measurement_input_abstain_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_physical_existence_atom_is_required_not_unique_bind():
    receipts = (
        {"kind": "raster_physical_existence_atom"},
    )
    sanitised = cursor_physical_existence_atom_is_required(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_physical_existence_atom_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_physical_existence_atom_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_physical_existence_atom_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_physical_existence_atom_receipts=pkt.get(
            "raster_physical_existence_atom_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["physical_existence_atom_is_required"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_physical_existence_atom_receipts=pkt.get(
            "raster_physical_existence_atom_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_physical_existence_atom_receipts=pkt.get(
            "raster_physical_existence_atom_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_tiny_or_untraceable_loop_is_not_room_not_unique_bind():
    receipts = (
        {"kind": "raster_tiny_or_untraceable_loop"},
    )
    sanitised = cursor_tiny_or_untraceable_loop_is_not_room(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_tiny_loop_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_tiny_loop_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_tiny_loop_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_tiny_loop_receipts=pkt.get(
            "raster_tiny_loop_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["tiny_or_untraceable_loop_is_not_room"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_tiny_loop_receipts=pkt.get(
            "raster_tiny_loop_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_tiny_loop_receipts=pkt.get(
            "raster_tiny_loop_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_unsafe_viewport_is_not_topology_not_unique_bind():
    receipts = (
        {"kind": "raster_unsafe_viewport"},
    )
    sanitised = cursor_unsafe_viewport_is_not_topology(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unsafe_viewport_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unsafe_viewport_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unsafe_viewport_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unsafe_viewport_receipts=pkt.get(
            "raster_unsafe_viewport_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unsafe_viewport_is_not_topology"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unsafe_viewport_receipts=pkt.get(
            "raster_unsafe_viewport_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unsafe_viewport_receipts=pkt.get(
            "raster_unsafe_viewport_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_junction_review_is_not_chain_not_unique_bind():
    receipts = (
        {"kind": "raster_junction_review"},
    )
    sanitised = cursor_junction_review_is_not_chain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_junction_review_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_junction_review_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_junction_review_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_junction_review_receipts=pkt.get(
            "raster_junction_review_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["junction_review_is_not_chain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_junction_review_receipts=pkt.get(
            "raster_junction_review_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_junction_review_receipts=pkt.get(
            "raster_junction_review_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_dashed_or_layer_metadata_is_not_discard_not_unique_bind():
    receipts = (
        {"kind": "raster_dashed_or_layer_metadata"},
    )
    sanitised = cursor_dashed_or_layer_metadata_is_not_discard(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_dashed_layer_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_dashed_layer_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_dashed_layer_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_dashed_layer_receipts=pkt.get(
            "raster_dashed_layer_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["dashed_or_layer_metadata_is_not_discard"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_dashed_layer_receipts=pkt.get(
            "raster_dashed_layer_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_dashed_layer_receipts=pkt.get(
            "raster_dashed_layer_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_scale_binding_requires_firm_measurement_not_unique_bind():
    receipts = (
        {"kind": "raster_scale_binding_unfirm"},
    )
    sanitised = cursor_scale_binding_requires_firm_measurement(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_scale_binding_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_scale_binding_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_scale_binding_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_scale_binding_receipts=pkt.get(
            "raster_scale_binding_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["scale_binding_requires_firm_measurement"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_scale_binding_receipts=pkt.get(
            "raster_scale_binding_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_scale_binding_receipts=pkt.get(
            "raster_scale_binding_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["scale_authority"] is False


def test_unpaired_dangling_end_is_not_host_not_unique_bind():
    receipts = (
        {"kind": "raster_unpaired_dangling_end"},
    )
    sanitised = cursor_unpaired_dangling_end_is_not_host(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["ambiguous_host"] is True
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_dangling_end_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_dangling_end_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_dangling_end_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_dangling_end_receipts=pkt.get(
            "raster_dangling_end_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unpaired_dangling_end_is_not_host"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_dangling_end_receipts=pkt.get(
            "raster_dangling_end_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_dangling_end_receipts=pkt.get(
            "raster_dangling_end_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_stale_or_conflicting_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_stale_or_conflicting"},
    )
    sanitised = cursor_stale_or_conflicting_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_stale_conflict_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_stale_conflict_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_stale_conflict_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_stale_conflict_receipts=pkt.get(
            "raster_stale_conflict_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["stale_or_conflicting_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_stale_conflict_receipts=pkt.get(
            "raster_stale_conflict_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_stale_conflict_receipts=pkt.get(
            "raster_stale_conflict_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False


def test_typical_door_width_is_not_scale_not_unique_bind():
    receipts = (
        {"kind": "raster_typical_door_width"},
    )
    sanitised = cursor_typical_door_width_is_not_scale(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_typical_door_width_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_typical_door_width_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_typical_door_width_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_typical_door_width_receipts=pkt.get(
            "raster_typical_door_width_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["typical_door_width_is_not_scale"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_typical_door_width_receipts=pkt.get(
            "raster_typical_door_width_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_typical_door_width_receipts=pkt.get(
            "raster_typical_door_width_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["scale_authority"] is False


def test_generic_figured_dimension_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_generic_figured_dimension"},
    )
    sanitised = cursor_generic_figured_dimension_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_generic_figured_dimension_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_generic_figured_dimension_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_generic_figured_dimension_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_generic_figured_dimension_receipts=pkt.get(
            "raster_generic_figured_dimension_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["generic_figured_dimension_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_generic_figured_dimension_receipts=pkt.get(
            "raster_generic_figured_dimension_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_generic_figured_dimension_receipts=pkt.get(
            "raster_generic_figured_dimension_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_generic_figured_dimension_receipts"]) == 1


def test_l_corner_or_endpoint_is_not_chain_not_unique_bind():
    receipts = (
        {"kind": "raster_l_corner_or_endpoint"},
    )
    sanitised = cursor_l_corner_or_endpoint_is_not_chain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_l_corner_endpoint_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_l_corner_endpoint_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_l_corner_endpoint_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_l_corner_endpoint_receipts=pkt.get(
            "raster_l_corner_endpoint_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["l_corner_or_endpoint_is_not_chain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_l_corner_endpoint_receipts=pkt.get(
            "raster_l_corner_endpoint_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_l_corner_endpoint_receipts=pkt.get(
            "raster_l_corner_endpoint_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_l_corner_endpoint_receipts"]) == 1


def test_two_wall_host_is_ambiguous_not_unique_bind():
    receipts = (
        {"kind": "raster_two_wall_host"},
    )
    sanitised = cursor_two_wall_host_is_ambiguous(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["hosted_opening_authorized"] is False
    assert sanitised["ambiguous_host"] is True
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_two_wall_host_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_two_wall_host_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_two_wall_host_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_two_wall_host_receipts=pkt.get(
            "raster_two_wall_host_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["two_wall_host_is_ambiguous"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_two_wall_host_receipts=pkt.get(
            "raster_two_wall_host_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_two_wall_host_receipts=pkt.get(
            "raster_two_wall_host_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_two_wall_host_receipts"]) == 1


def test_graphic_scale_bar_is_not_page_scale_not_unique_bind():
    receipts = (
        {"kind": "raster_graphic_scale_bar"},
    )
    sanitised = cursor_graphic_scale_bar_is_not_page_scale(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_graphic_scale_bar_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_graphic_scale_bar_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_graphic_scale_bar_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_graphic_scale_bar_receipts=pkt.get(
            "raster_graphic_scale_bar_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["graphic_scale_bar_is_not_page_scale"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_graphic_scale_bar_receipts=pkt.get(
            "raster_graphic_scale_bar_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_graphic_scale_bar_receipts=pkt.get(
            "raster_graphic_scale_bar_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["scale_authority"] is False
    assert len(copied["raster_graphic_scale_bar_receipts"]) == 1


def test_cid_decoded_label_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_cid_decoded_label"},
    )
    sanitised = cursor_cid_decoded_label_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_cid_decoded_label_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_cid_decoded_label_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_cid_decoded_label_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_cid_decoded_label_receipts=pkt.get(
            "raster_cid_decoded_label_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["cid_decoded_label_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_cid_decoded_label_receipts=pkt.get(
            "raster_cid_decoded_label_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_cid_decoded_label_receipts=pkt.get(
            "raster_cid_decoded_label_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_cid_decoded_label_receipts"]) == 1


def test_derived_viewport_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_derived_viewport"},
    )
    sanitised = cursor_derived_viewport_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_derived_viewport_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_derived_viewport_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_derived_viewport_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_derived_viewport_receipts=pkt.get(
            "raster_derived_viewport_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["derived_viewport_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_derived_viewport_receipts=pkt.get(
            "raster_derived_viewport_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_derived_viewport_receipts=pkt.get(
            "raster_derived_viewport_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_derived_viewport_receipts"]) == 1


def test_non_representative_wall_must_not_publish_not_unique_bind():
    receipts = (
        {"kind": "raster_non_representative_wall"},
    )
    sanitised = cursor_non_representative_wall_must_not_publish(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_non_representative_wall_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_non_representative_wall_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_non_representative_wall_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_non_representative_wall_receipts=pkt.get(
            "raster_non_representative_wall_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["non_representative_wall_must_not_publish"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_non_representative_wall_receipts=pkt.get(
            "raster_non_representative_wall_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_non_representative_wall_receipts=pkt.get(
            "raster_non_representative_wall_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_non_representative_wall_receipts"]) == 1


def test_entity_status_disagreement_is_rejected_not_unique_bind():
    receipts = (
        {"kind": "raster_entity_status_disagreement"},
    )
    sanitised = cursor_entity_status_disagreement_is_rejected(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_entity_status_disagreement_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_entity_status_disagreement_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_entity_status_disagreement_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_entity_status_disagreement_receipts=pkt.get(
            "raster_entity_status_disagreement_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["entity_status_disagreement_is_rejected"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_entity_status_disagreement_receipts=pkt.get(
            "raster_entity_status_disagreement_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_entity_status_disagreement_receipts=pkt.get(
            "raster_entity_status_disagreement_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_entity_status_disagreement_receipts"]) == 1


def test_shadow_graph_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_shadow_graph"},
    )
    sanitised = cursor_shadow_graph_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_shadow_graph_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_shadow_graph_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_shadow_graph_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_shadow_graph_receipts=pkt.get(
            "raster_shadow_graph_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["shadow_graph_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_shadow_graph_receipts=pkt.get(
            "raster_shadow_graph_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_shadow_graph_receipts=pkt.get(
            "raster_shadow_graph_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_shadow_graph_receipts"]) == 1


def test_rejected_crossing_is_not_chain_not_unique_bind():
    receipts = (
        {"kind": "raster_rejected_crossing"},
    )
    sanitised = cursor_rejected_crossing_is_not_chain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_rejected_crossing_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_rejected_crossing_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_rejected_crossing_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_rejected_crossing_receipts=pkt.get(
            "raster_rejected_crossing_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["rejected_crossing_is_not_chain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_rejected_crossing_receipts=pkt.get(
            "raster_rejected_crossing_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_rejected_crossing_receipts=pkt.get(
            "raster_rejected_crossing_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_rejected_crossing_receipts"]) == 1


def test_unresolved_junction_is_not_chain_not_unique_bind():
    receipts = (
        {"kind": "raster_unresolved_junction"},
    )
    sanitised = cursor_unresolved_junction_is_not_chain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unresolved_junction_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unresolved_junction_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unresolved_junction_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unresolved_junction_receipts=pkt.get(
            "raster_unresolved_junction_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unresolved_junction_is_not_chain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unresolved_junction_receipts=pkt.get(
            "raster_unresolved_junction_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unresolved_junction_receipts=pkt.get(
            "raster_unresolved_junction_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unresolved_junction_receipts"]) == 1


def test_default_ceiling_height_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_default_ceiling_height"},
    )
    sanitised = cursor_default_ceiling_height_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_default_ceiling_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_default_ceiling_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_default_ceiling_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_default_ceiling_height_receipts=pkt.get(
            "raster_default_ceiling_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["default_ceiling_height_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_default_ceiling_height_receipts=pkt.get(
            "raster_default_ceiling_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_default_ceiling_height_receipts=pkt.get(
            "raster_default_ceiling_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["height_authority"] is False
    assert len(copied["raster_default_ceiling_height_receipts"]) == 1


def test_jobhub_blocked_row_is_refused_not_unique_bind():
    receipts = (
        {"kind": "raster_jobhub_blocked_row"},
    )
    sanitised = cursor_jobhub_blocked_row_is_refused(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["commercial_publishable"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_jobhub_blocked_row_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_jobhub_blocked_row_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_jobhub_blocked_row_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_jobhub_blocked_row_receipts=pkt.get(
            "raster_jobhub_blocked_row_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["jobhub_blocked_row_is_refused"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_jobhub_blocked_row_receipts=pkt.get(
            "raster_jobhub_blocked_row_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_jobhub_blocked_row_receipts=pkt.get(
            "raster_jobhub_blocked_row_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert copied["commercial_publishable"] is False
    assert len(copied["raster_jobhub_blocked_row_receipts"]) == 1


def test_text_frame_is_not_a_discard_not_unique_bind():
    receipts = (
        {"kind": "raster_text_frame"},
    )
    sanitised = cursor_text_frame_is_not_a_discard(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_text_frame_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_text_frame_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_text_frame_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_text_frame_receipts=pkt.get(
            "raster_text_frame_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["text_frame_is_not_a_discard"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_text_frame_receipts=pkt.get(
            "raster_text_frame_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_text_frame_receipts=pkt.get(
            "raster_text_frame_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_text_frame_receipts"]) == 1


def test_cross_project_authority_is_rejected_not_unique_bind():
    receipts = (
        {"kind": "raster_cross_project_authority"},
    )
    sanitised = cursor_cross_project_authority_is_rejected(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_cross_project_authority_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_cross_project_authority_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_cross_project_authority_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_cross_project_authority_receipts=pkt.get(
            "raster_cross_project_authority_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["cross_project_authority_is_rejected"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_cross_project_authority_receipts=pkt.get(
            "raster_cross_project_authority_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_cross_project_authority_receipts=pkt.get(
            "raster_cross_project_authority_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_cross_project_authority_receipts"]) == 1


def test_stale_signed_receipt_is_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_stale_signed_receipt"},
    )
    sanitised = cursor_stale_signed_receipt_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["mutates_signed_customer"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_stale_signed_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_stale_signed_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_stale_signed_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_stale_signed_receipts=pkt.get(
            "raster_stale_signed_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["stale_signed_receipt_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_stale_signed_receipts=pkt.get(
            "raster_stale_signed_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_stale_signed_receipts=pkt.get(
            "raster_stale_signed_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_stale_signed_receipts"]) == 1


def test_silent_identity_conflict_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_silent_identity_conflict"},
    )
    sanitised = cursor_silent_identity_conflict_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_silent_identity_conflict_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_silent_identity_conflict_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_silent_identity_conflict_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_silent_identity_conflict_receipts=pkt.get(
            "raster_silent_identity_conflict_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["silent_identity_conflict_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_silent_identity_conflict_receipts=pkt.get(
            "raster_silent_identity_conflict_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_silent_identity_conflict_receipts=pkt.get(
            "raster_silent_identity_conflict_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_silent_identity_conflict_receipts"]) == 1


def test_partial_opening_universe_is_not_count_not_unique_bind():
    receipts = (
        {"kind": "raster_partial_opening_universe"},
    )
    sanitised = cursor_partial_opening_universe_is_not_count(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["count_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_partial_opening_universe_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_partial_opening_universe_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_partial_opening_universe_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_partial_opening_universe_receipts=pkt.get(
            "raster_partial_opening_universe_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["partial_opening_universe_is_not_count"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_partial_opening_universe_receipts=pkt.get(
            "raster_partial_opening_universe_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_partial_opening_universe_receipts=pkt.get(
            "raster_partial_opening_universe_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_partial_opening_universe_receipts"]) == 1


def test_commit_receipt_bypass_is_rejected_not_unique_bind():
    receipts = (
        {"kind": "raster_commit_receipt_bypass"},
    )
    sanitised = cursor_commit_receipt_bypass_is_rejected(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["verification_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_commit_receipt_bypass_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_commit_receipt_bypass_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_commit_receipt_bypass_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_commit_receipt_bypass_receipts=pkt.get(
            "raster_commit_receipt_bypass_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["commit_receipt_bypass_is_rejected"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_commit_receipt_bypass_receipts=pkt.get(
            "raster_commit_receipt_bypass_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_commit_receipt_bypass_receipts=pkt.get(
            "raster_commit_receipt_bypass_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_commit_receipt_bypass_receipts"]) == 1


def test_duplicated_nested_json_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_duplicated_nested_json"},
    )
    sanitised = cursor_duplicated_nested_json_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["parse_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_duplicated_nested_json_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_duplicated_nested_json_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_duplicated_nested_json_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_duplicated_nested_json_receipts=pkt.get(
            "raster_duplicated_nested_json_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["duplicated_nested_json_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_duplicated_nested_json_receipts=pkt.get(
            "raster_duplicated_nested_json_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_duplicated_nested_json_receipts=pkt.get(
            "raster_duplicated_nested_json_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_duplicated_nested_json_receipts"]) == 1


def test_hosted_opening_wall_binding_is_diagnostic_not_unique_bind():
    receipts = (
        {"kind": "raster_hosted_opening_wall_binding"},
    )
    sanitised = cursor_hosted_opening_wall_binding_is_diagnostic(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["host_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_hosted_opening_wall_binding_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_hosted_opening_wall_binding_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_hosted_opening_wall_binding_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_hosted_opening_wall_binding_receipts=pkt.get(
            "raster_hosted_opening_wall_binding_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["hosted_opening_wall_binding_is_diagnostic"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_hosted_opening_wall_binding_receipts=pkt.get(
            "raster_hosted_opening_wall_binding_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_hosted_opening_wall_binding_receipts=pkt.get(
            "raster_hosted_opening_wall_binding_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_hosted_opening_wall_binding_receipts"]) == 1


def test_ranking_corroborated_is_not_host_not_unique_bind():
    receipts = (
        {"kind": "raster_ranking_corroborated"},
    )
    sanitised = cursor_ranking_corroborated_is_not_host(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["ranking_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_ranking_corroborated_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_ranking_corroborated_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_ranking_corroborated_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_ranking_corroborated_receipts=pkt.get(
            "raster_ranking_corroborated_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["ranking_corroborated_is_not_host"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_ranking_corroborated_receipts=pkt.get(
            "raster_ranking_corroborated_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_ranking_corroborated_receipts=pkt.get(
            "raster_ranking_corroborated_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_ranking_corroborated_receipts"]) == 1


def test_default_two_point_eight_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_default_two_point_eight"},
    )
    sanitised = cursor_default_two_point_eight_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_default_two_point_eight_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_default_two_point_eight_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_default_two_point_eight_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_default_two_point_eight_receipts=pkt.get(
            "raster_default_two_point_eight_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["default_two_point_eight_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_default_two_point_eight_receipts=pkt.get(
            "raster_default_two_point_eight_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_default_two_point_eight_receipts=pkt.get(
            "raster_default_two_point_eight_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_default_two_point_eight_receipts"]) == 1


def test_w10_takeoff_eligible_stays_false_not_unique_bind():
    receipts = (
        {"kind": "raster_w10_takeoff_eligible"},
    )
    sanitised = cursor_w10_takeoff_eligible_stays_false(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["deduction_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w10_takeoff_eligible_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w10_takeoff_eligible_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w10_takeoff_eligible_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w10_takeoff_eligible_receipts=pkt.get(
            "raster_w10_takeoff_eligible_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w10_takeoff_eligible_stays_false"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w10_takeoff_eligible_receipts=pkt.get(
            "raster_w10_takeoff_eligible_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w10_takeoff_eligible_receipts=pkt.get(
            "raster_w10_takeoff_eligible_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w10_takeoff_eligible_receipts"]) == 1


def test_unproven_opening_kind_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_unproven_opening_kind"},
    )
    sanitised = cursor_unproven_opening_kind_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["kind_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unproven_opening_kind_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unproven_opening_kind_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unproven_opening_kind_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unproven_opening_kind_receipts=pkt.get(
            "raster_unproven_opening_kind_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unproven_opening_kind_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unproven_opening_kind_receipts=pkt.get(
            "raster_unproven_opening_kind_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unproven_opening_kind_receipts=pkt.get(
            "raster_unproven_opening_kind_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unproven_opening_kind_receipts"]) == 1


def test_unpublished_source_room_face_is_not_finish_not_unique_bind():
    receipts = (
        {"kind": "raster_unpublished_source_room_face"},
    )
    sanitised = cursor_unpublished_source_room_face_is_not_finish(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["finish_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unpublished_source_room_face_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unpublished_source_room_face_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unpublished_source_room_face_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unpublished_source_room_face_receipts=pkt.get(
            "raster_unpublished_source_room_face_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unpublished_source_room_face_is_not_finish"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unpublished_source_room_face_receipts=pkt.get(
            "raster_unpublished_source_room_face_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unpublished_source_room_face_receipts=pkt.get(
            "raster_unpublished_source_room_face_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unpublished_source_room_face_receipts"]) == 1


def test_missing_host_is_not_opening_not_unique_bind():
    receipts = (
        {"kind": "raster_missing_host"},
    )
    sanitised = cursor_missing_host_is_not_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["host_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_missing_host_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_missing_host_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_missing_host_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_missing_host_receipts=pkt.get(
            "raster_missing_host_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["missing_host_is_not_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_missing_host_receipts=pkt.get(
            "raster_missing_host_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_missing_host_receipts=pkt.get(
            "raster_missing_host_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_missing_host_receipts"]) == 1


def test_unproven_frame_is_not_opening_not_unique_bind():
    receipts = (
        {"kind": "raster_unproven_frame"},
    )
    sanitised = cursor_unproven_frame_is_not_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["frame_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unproven_frame_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unproven_frame_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unproven_frame_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unproven_frame_receipts=pkt.get(
            "raster_unproven_frame_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unproven_frame_is_not_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unproven_frame_receipts=pkt.get(
            "raster_unproven_frame_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unproven_frame_receipts=pkt.get(
            "raster_unproven_frame_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unproven_frame_receipts"]) == 1


def test_elevation_frame_area_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_elevation_frame_area"},
    )
    sanitised = cursor_elevation_frame_area_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["area_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_elevation_frame_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_elevation_frame_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_elevation_frame_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_elevation_frame_area_receipts=pkt.get(
            "raster_elevation_frame_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["elevation_frame_area_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_elevation_frame_area_receipts=pkt.get(
            "raster_elevation_frame_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_elevation_frame_area_receipts=pkt.get(
            "raster_elevation_frame_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_elevation_frame_area_receipts"]) == 1


def test_diagnostic_substage_is_not_score_not_unique_bind():
    receipts = (
        {"kind": "raster_diagnostic_substage"},
    )
    sanitised = cursor_diagnostic_substage_is_not_score(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["score_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_diagnostic_substage_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_diagnostic_substage_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_diagnostic_substage_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_diagnostic_substage_receipts=pkt.get(
            "raster_diagnostic_substage_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["diagnostic_substage_is_not_score"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_diagnostic_substage_receipts=pkt.get(
            "raster_diagnostic_substage_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_diagnostic_substage_receipts=pkt.get(
            "raster_diagnostic_substage_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_diagnostic_substage_receipts"]) == 1


def test_unpublished_room_outline_is_not_finish_not_unique_bind():
    receipts = (
        {"kind": "raster_unpublished_room_outline"},
    )
    sanitised = cursor_unpublished_room_outline_is_not_finish(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["finish_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unpublished_room_outline_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unpublished_room_outline_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unpublished_room_outline_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unpublished_room_outline_receipts=pkt.get(
            "raster_unpublished_room_outline_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unpublished_room_outline_is_not_finish"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unpublished_room_outline_receipts=pkt.get(
            "raster_unpublished_room_outline_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unpublished_room_outline_receipts=pkt.get(
            "raster_unpublished_room_outline_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unpublished_room_outline_receipts"]) == 1


def test_assumed_external_door_height_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_assumed_external_door_height"},
    )
    sanitised = cursor_assumed_external_door_height_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_assumed_external_door_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_assumed_external_door_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_assumed_external_door_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_assumed_external_door_height_receipts=pkt.get(
            "raster_assumed_external_door_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["assumed_external_door_height_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_assumed_external_door_height_receipts=pkt.get(
            "raster_assumed_external_door_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_assumed_external_door_height_receipts=pkt.get(
            "raster_assumed_external_door_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_assumed_external_door_height_receipts"]) == 1


def test_candidate_topology_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_candidate_topology"},
    )
    sanitised = cursor_candidate_topology_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["topology_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_candidate_topology_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_candidate_topology_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_candidate_topology_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_candidate_topology_receipts=pkt.get(
            "raster_candidate_topology_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["candidate_topology_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_candidate_topology_receipts=pkt.get(
            "raster_candidate_topology_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_candidate_topology_receipts=pkt.get(
            "raster_candidate_topology_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_candidate_topology_receipts"]) == 1


def test_unpublished_finish_definition_is_not_occurrence_not_unique_bind():
    receipts = (
        {"kind": "raster_unpublished_finish_definition"},
    )
    sanitised = cursor_unpublished_finish_definition_is_not_occurrence(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["occurrence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unpublished_finish_definition_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unpublished_finish_definition_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unpublished_finish_definition_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unpublished_finish_definition_receipts=pkt.get(
            "raster_unpublished_finish_definition_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unpublished_finish_definition_is_not_occurrence"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unpublished_finish_definition_receipts=pkt.get(
            "raster_unpublished_finish_definition_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unpublished_finish_definition_receipts=pkt.get(
            "raster_unpublished_finish_definition_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unpublished_finish_definition_receipts"]) == 1


def test_incomplete_schedule_is_not_count_not_unique_bind():
    receipts = (
        {"kind": "raster_incomplete_schedule"},
    )
    sanitised = cursor_incomplete_schedule_is_not_count(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["count_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_incomplete_schedule_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_incomplete_schedule_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_incomplete_schedule_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_incomplete_schedule_receipts=pkt.get(
            "raster_incomplete_schedule_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["incomplete_schedule_is_not_count"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_incomplete_schedule_receipts=pkt.get(
            "raster_incomplete_schedule_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_incomplete_schedule_receipts=pkt.get(
            "raster_incomplete_schedule_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_incomplete_schedule_receipts"]) == 1


def test_undocumented_raked_pitch_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_undocumented_raked_pitch"},
    )
    sanitised = cursor_undocumented_raked_pitch_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["pitch_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_undocumented_raked_pitch_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_undocumented_raked_pitch_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_undocumented_raked_pitch_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_undocumented_raked_pitch_receipts=pkt.get(
            "raster_undocumented_raked_pitch_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["undocumented_raked_pitch_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_undocumented_raked_pitch_receipts=pkt.get(
            "raster_undocumented_raked_pitch_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_undocumented_raked_pitch_receipts=pkt.get(
            "raster_undocumented_raked_pitch_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_undocumented_raked_pitch_receipts"]) == 1


def test_ceiling_plan_without_independent_frame_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_ceiling_without_independent_frame"},
    )
    sanitised = cursor_ceiling_plan_without_independent_frame_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["independent_frame_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_ceiling_without_independent_frame_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_ceiling_without_independent_frame_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_ceiling_without_independent_frame_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_ceiling_without_independent_frame_receipts=pkt.get(
            "raster_ceiling_without_independent_frame_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["ceiling_plan_without_independent_frame_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_ceiling_without_independent_frame_receipts=pkt.get(
            "raster_ceiling_without_independent_frame_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_ceiling_without_independent_frame_receipts=pkt.get(
            "raster_ceiling_without_independent_frame_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_ceiling_without_independent_frame_receipts"]) == 1


def test_fill_without_void_is_not_opening_not_unique_bind():
    receipts = (
        {"kind": "raster_fill_without_void"},
    )
    sanitised = cursor_fill_without_void_is_not_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["fill_authority"] is False
    assert sanitised["void_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_fill_without_void_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_fill_without_void_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_fill_without_void_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_fill_without_void_receipts=pkt.get(
            "raster_fill_without_void_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["fill_without_void_is_not_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_fill_without_void_receipts=pkt.get(
            "raster_fill_without_void_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_fill_without_void_receipts=pkt.get(
            "raster_fill_without_void_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_fill_without_void_receipts"]) == 1


def test_schedule_type_is_not_opening_not_unique_bind():
    receipts = (
        {"kind": "raster_schedule_type_without_opening"},
    )
    sanitised = cursor_schedule_type_is_not_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["type_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_schedule_type_without_opening_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_schedule_type_without_opening_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_schedule_type_without_opening_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_schedule_type_without_opening_receipts=pkt.get(
            "raster_schedule_type_without_opening_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["schedule_type_is_not_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_schedule_type_without_opening_receipts=pkt.get(
            "raster_schedule_type_without_opening_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_schedule_type_without_opening_receipts=pkt.get(
            "raster_schedule_type_without_opening_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_schedule_type_without_opening_receipts"]) == 1


def test_competing_cross_sheet_registration_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_competing_cross_sheet_registration"},
    )
    sanitised = cursor_competing_cross_sheet_registration_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["registration_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_competing_cross_sheet_registration_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_competing_cross_sheet_registration_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_competing_cross_sheet_registration_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_competing_cross_sheet_registration_receipts=pkt.get(
            "raster_competing_cross_sheet_registration_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["competing_cross_sheet_registration_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_competing_cross_sheet_registration_receipts=pkt.get(
            "raster_competing_cross_sheet_registration_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_competing_cross_sheet_registration_receipts=pkt.get(
            "raster_competing_cross_sheet_registration_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_competing_cross_sheet_registration_receipts"]) == 1


def test_unordered_width_height_is_not_two_axis_not_unique_bind():
    receipts = (
        {"kind": "raster_unordered_width_height"},
    )
    sanitised = cursor_unordered_width_height_is_not_two_axis(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["axis_order_authority"] is False
    assert sanitised["two_axis_opening"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unordered_width_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unordered_width_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unordered_width_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unordered_width_height_receipts=pkt.get(
            "raster_unordered_width_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unordered_width_height_is_not_two_axis"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unordered_width_height_receipts=pkt.get(
            "raster_unordered_width_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unordered_width_height_receipts=pkt.get(
            "raster_unordered_width_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unordered_width_height_receipts"]) == 1


def test_plain_floor_area_is_not_finish_not_unique_bind():
    receipts = (
        {"kind": "raster_plain_floor_area"},
    )
    sanitised = cursor_plain_floor_area_is_not_finish(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["finish_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_plain_floor_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_plain_floor_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_plain_floor_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_plain_floor_area_receipts=pkt.get(
            "raster_plain_floor_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["plain_floor_area_is_not_finish"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_plain_floor_area_receipts=pkt.get(
            "raster_plain_floor_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_plain_floor_area_receipts=pkt.get(
            "raster_plain_floor_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_plain_floor_area_receipts"]) == 1


def test_w5_floor_area_is_not_quantity_not_unique_bind():
    receipts = (
        {"kind": "raster_w5_floor_area"},
    )
    sanitised = cursor_w5_floor_area_is_not_quantity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["area_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w5_floor_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w5_floor_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w5_floor_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w5_floor_area_receipts=pkt.get(
            "raster_w5_floor_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w5_floor_area_is_not_quantity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w5_floor_area_receipts=pkt.get(
            "raster_w5_floor_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w5_floor_area_receipts=pkt.get(
            "raster_w5_floor_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w5_floor_area_receipts"]) == 1


def test_figured_area_is_not_opening_not_unique_bind():
    receipts = (
        {"kind": "raster_figured_area"},
    )
    sanitised = cursor_figured_area_is_not_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["host_authority"] is False
    assert sanitised["frame_authority"] is False
    assert sanitised["void_authority"] is False
    assert sanitised["count_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_figured_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_figured_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_figured_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_figured_area_receipts=pkt.get(
            "raster_figured_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["figured_area_is_not_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_figured_area_receipts=pkt.get(
            "raster_figured_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_figured_area_receipts=pkt.get(
            "raster_figured_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_figured_area_receipts"]) == 1


def test_w10_deduction_authority_stays_false_not_unique_bind():
    receipts = (
        {"kind": "raster_w10_deduction_authority"},
    )
    sanitised = cursor_w10_deduction_authority_stays_false(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["deduction_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w10_deduction_authority_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w10_deduction_authority_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w10_deduction_authority_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w10_deduction_authority_receipts=pkt.get(
            "raster_w10_deduction_authority_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w10_deduction_authority_stays_false"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w10_deduction_authority_receipts=pkt.get(
            "raster_w10_deduction_authority_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w10_deduction_authority_receipts=pkt.get(
            "raster_w10_deduction_authority_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w10_deduction_authority_receipts"]) == 1


def test_w9_does_not_mutate_topology_not_unique_bind():
    receipts = (
        {"kind": "raster_w9_topology"},
    )
    sanitised = cursor_w9_does_not_mutate_topology(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["mutates_topology"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w9_topology_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w9_topology_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w9_topology_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w9_topology_receipts=pkt.get(
            "raster_w9_topology_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w9_does_not_mutate_topology"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w9_topology_receipts=pkt.get(
            "raster_w9_topology_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w9_topology_receipts=pkt.get(
            "raster_w9_topology_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w9_topology_receipts"]) == 1


def test_w4_length_is_not_quantity_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_length"},
    )
    sanitised = cursor_w4_length_is_not_quantity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["length_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_length_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_length_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_length_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_length_receipts=pkt.get(
            "raster_w4_length_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_length_is_not_quantity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_length_receipts=pkt.get(
            "raster_w4_length_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_length_receipts=pkt.get(
            "raster_w4_length_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_length_receipts"]) == 1


def test_w4_thickness_is_not_authority_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_thickness"},
    )
    sanitised = cursor_w4_thickness_is_not_authority(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["thickness_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_thickness_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_thickness_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_thickness_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_thickness_receipts=pkt.get(
            "raster_w4_thickness_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_thickness_is_not_authority"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_thickness_receipts=pkt.get(
            "raster_w4_thickness_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_thickness_receipts=pkt.get(
            "raster_w4_thickness_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_thickness_receipts"]) == 1


def test_finish_under_wall_is_not_finish_not_unique_bind():
    receipts = (
        {"kind": "raster_finish_under_wall"},
    )
    sanitised = cursor_finish_under_wall_is_not_finish(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["finish_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_finish_under_wall_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_finish_under_wall_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_finish_under_wall_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_finish_under_wall_receipts=pkt.get(
            "raster_finish_under_wall_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["finish_under_wall_is_not_finish"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_finish_under_wall_receipts=pkt.get(
            "raster_finish_under_wall_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_finish_under_wall_receipts=pkt.get(
            "raster_finish_under_wall_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_finish_under_wall_receipts"]) == 1


def test_w10_height_is_not_quantity_not_unique_bind():
    receipts = (
        {"kind": "raster_w10_height"},
    )
    sanitised = cursor_w10_height_is_not_quantity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w10_height_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w10_height_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w10_height_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w10_height_receipts=pkt.get(
            "raster_w10_height_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w10_height_is_not_quantity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w10_height_receipts=pkt.get(
            "raster_w10_height_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w10_height_receipts=pkt.get(
            "raster_w10_height_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w10_height_receipts"]) == 1


def test_w10_openings_are_not_universe_not_unique_bind():
    receipts = (
        {"kind": "raster_w10_openings"},
    )
    sanitised = cursor_w10_openings_are_not_universe(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w10_openings_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w10_openings_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w10_openings_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w10_openings_receipts=pkt.get(
            "raster_w10_openings_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w10_openings_are_not_universe"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w10_openings_receipts=pkt.get(
            "raster_w10_openings_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w10_openings_receipts=pkt.get(
            "raster_w10_openings_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w10_openings_receipts"]) == 1


def test_multiple_snapshots_are_never_aliased_not_unique_bind():
    receipts = (
        {"kind": "raster_multiple_snapshot"},
    )
    sanitised = cursor_multiple_snapshots_are_never_aliased(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["snapshot_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_multiple_snapshot_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_multiple_snapshot_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_multiple_snapshot_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_multiple_snapshot_receipts=pkt.get(
            "raster_multiple_snapshot_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["multiple_snapshots_are_never_aliased"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_multiple_snapshot_receipts=pkt.get(
            "raster_multiple_snapshot_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_multiple_snapshot_receipts=pkt.get(
            "raster_multiple_snapshot_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_multiple_snapshot_receipts"]) == 1


def test_w7_host_is_not_opening_not_unique_bind():
    receipts = (
        {"kind": "raster_w7_host"},
    )
    sanitised = cursor_w7_host_is_not_opening(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w7_host_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w7_host_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w7_host_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w7_host_receipts=pkt.get(
            "raster_w7_host_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w7_host_is_not_opening"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w7_host_receipts=pkt.get(
            "raster_w7_host_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w7_host_receipts=pkt.get(
            "raster_w7_host_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w7_host_receipts"]) == 1


def test_duplicate_wall_ids_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_duplicate_wall_id"},
    )
    sanitised = cursor_duplicate_wall_ids_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_duplicate_wall_id_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_duplicate_wall_id_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_duplicate_wall_id_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_duplicate_wall_id_receipts=pkt.get(
            "raster_duplicate_wall_id_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["duplicate_wall_ids_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_duplicate_wall_id_receipts=pkt.get(
            "raster_duplicate_wall_id_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_duplicate_wall_id_receipts=pkt.get(
            "raster_duplicate_wall_id_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_duplicate_wall_id_receipts"]) == 1


def test_overlapping_source_segments_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_overlapping_source_segment"},
    )
    sanitised = cursor_overlapping_source_segments_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_overlapping_source_segment_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_overlapping_source_segment_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_overlapping_source_segment_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_overlapping_source_segment_receipts=pkt.get(
            "raster_overlapping_source_segment_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["overlapping_source_segments_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_overlapping_source_segment_receipts=pkt.get(
            "raster_overlapping_source_segment_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_overlapping_source_segment_receipts=pkt.get(
            "raster_overlapping_source_segment_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_overlapping_source_segment_receipts"]) == 1


def test_bare_viewport_or_level_is_not_distinct_not_unique_bind():
    receipts = (
        {"kind": "raster_bare_viewport_level"},
    )
    sanitised = cursor_bare_viewport_or_level_is_not_distinct(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_bare_viewport_level_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_bare_viewport_level_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_bare_viewport_level_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_bare_viewport_level_receipts=pkt.get(
            "raster_bare_viewport_level_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["bare_viewport_or_level_is_not_distinct"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_bare_viewport_level_receipts=pkt.get(
            "raster_bare_viewport_level_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_bare_viewport_level_receipts=pkt.get(
            "raster_bare_viewport_level_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_bare_viewport_level_receipts"]) == 1


def test_physical_identities_are_required_not_unique_bind():
    receipts = (
        {"kind": "raster_physical_identities"},
    )
    sanitised = cursor_physical_identities_are_required(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_physical_identities_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_physical_identities_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_physical_identities_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_physical_identities_receipts=pkt.get(
            "raster_physical_identities_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["physical_identities_are_required"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_physical_identities_receipts=pkt.get(
            "raster_physical_identities_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_physical_identities_receipts=pkt.get(
            "raster_physical_identities_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_physical_identities_receipts"]) == 1


def test_legacy_default_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_legacy_default"},
    )
    sanitised = cursor_legacy_default_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["height_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_legacy_default_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_legacy_default_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_legacy_default_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_legacy_default_receipts=pkt.get(
            "raster_legacy_default_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["legacy_default_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_legacy_default_receipts=pkt.get(
            "raster_legacy_default_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_legacy_default_receipts=pkt.get(
            "raster_legacy_default_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_legacy_default_receipts"]) == 1


def test_scale_binding_universe_must_be_complete_not_unique_bind():
    receipts = (
        {"kind": "raster_scale_binding_universe"},
    )
    sanitised = cursor_scale_binding_universe_must_be_complete(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_scale_binding_universe_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_scale_binding_universe_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_scale_binding_universe_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_scale_binding_universe_receipts=pkt.get(
            "raster_scale_binding_universe_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["scale_binding_universe_must_be_complete"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_scale_binding_universe_receipts=pkt.get(
            "raster_scale_binding_universe_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_scale_binding_universe_receipts=pkt.get(
            "raster_scale_binding_universe_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_scale_binding_universe_receipts"]) == 1


def test_default_collector_keeps_behavior_not_unique_bind():
    receipts = (
        {"kind": "raster_default_collector"},
    )
    sanitised = cursor_default_collector_keeps_behavior(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_default_collector_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_default_collector_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_default_collector_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_default_collector_receipts=pkt.get(
            "raster_default_collector_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["default_collector_keeps_behavior"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_default_collector_receipts=pkt.get(
            "raster_default_collector_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_default_collector_receipts=pkt.get(
            "raster_default_collector_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_default_collector_receipts"]) == 1


def test_historical_bodies_are_retained_not_unique_bind():
    receipts = (
        {"kind": "raster_historical_body"},
    )
    sanitised = cursor_historical_bodies_are_retained(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_historical_body_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_historical_body_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_historical_body_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_historical_body_receipts=pkt.get(
            "raster_historical_body_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["historical_bodies_are_retained"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_historical_body_receipts=pkt.get(
            "raster_historical_body_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_historical_body_receipts=pkt.get(
            "raster_historical_body_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_historical_body_receipts"]) == 1


def test_published_count_is_not_new_recovery_not_unique_bind():
    receipts = (
        {"kind": "raster_published_count"},
    )
    sanitised = cursor_published_count_is_not_new_recovery(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_published_count_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_published_count_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_published_count_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_published_count_receipts=pkt.get(
            "raster_published_count_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["published_count_is_not_new_recovery"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_published_count_receipts=pkt.get(
            "raster_published_count_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_published_count_receipts=pkt.get(
            "raster_published_count_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_published_count_receipts"]) == 1


def test_append_only_area_is_not_new_count_not_unique_bind():
    receipts = (
        {"kind": "raster_append_only_area"},
    )
    sanitised = cursor_append_only_area_is_not_new_count(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_append_only_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_append_only_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_append_only_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_append_only_area_receipts=pkt.get(
            "raster_append_only_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["append_only_area_is_not_new_count"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_append_only_area_receipts=pkt.get(
            "raster_append_only_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_append_only_area_receipts=pkt.get(
            "raster_append_only_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_append_only_area_receipts"]) == 1


def test_non_floor_plan_page_is_not_recovery_not_unique_bind():
    receipts = (
        {"kind": "raster_non_floor_plan_page"},
    )
    sanitised = cursor_non_floor_plan_page_is_not_recovery(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_non_floor_plan_page_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_non_floor_plan_page_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_non_floor_plan_page_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_non_floor_plan_page_receipts=pkt.get(
            "raster_non_floor_plan_page_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["non_floor_plan_page_is_not_recovery"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_non_floor_plan_page_receipts=pkt.get(
            "raster_non_floor_plan_page_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_non_floor_plan_page_receipts=pkt.get(
            "raster_non_floor_plan_page_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_non_floor_plan_page_receipts"]) == 1


def test_published_net_wall_is_not_new_recovery_not_unique_bind():
    receipts = (
        {"kind": "raster_published_net_wall"},
    )
    sanitised = cursor_published_net_wall_is_not_new_recovery(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_published_net_wall_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_published_net_wall_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_published_net_wall_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_published_net_wall_receipts=pkt.get(
            "raster_published_net_wall_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["published_net_wall_is_not_new_recovery"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_published_net_wall_receipts=pkt.get(
            "raster_published_net_wall_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_published_net_wall_receipts=pkt.get(
            "raster_published_net_wall_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_published_net_wall_receipts"]) == 1


def test_shadow_hosted_span_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_shadow_hosted_span"},
    )
    sanitised = cursor_shadow_hosted_span_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_shadow_hosted_span_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_shadow_hosted_span_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_shadow_hosted_span_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_shadow_hosted_span_receipts=pkt.get(
            "raster_shadow_hosted_span_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["shadow_hosted_span_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_shadow_hosted_span_receipts=pkt.get(
            "raster_shadow_hosted_span_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_shadow_hosted_span_receipts=pkt.get(
            "raster_shadow_hosted_span_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_shadow_hosted_span_receipts"]) == 1


def test_unsupported_opening_area_is_not_recovery_not_unique_bind():
    receipts = (
        {"kind": "raster_unsupported_opening_area"},
    )
    sanitised = cursor_unsupported_opening_area_is_not_recovery(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unsupported_opening_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unsupported_opening_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unsupported_opening_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unsupported_opening_area_receipts=pkt.get(
            "raster_unsupported_opening_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unsupported_opening_area_is_not_recovery"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unsupported_opening_area_receipts=pkt.get(
            "raster_unsupported_opening_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unsupported_opening_area_receipts=pkt.get(
            "raster_unsupported_opening_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unsupported_opening_area_receipts"]) == 1


def test_hosted_opening_evidence_found_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_hosted_evidence_found"},
    )
    sanitised = cursor_hosted_opening_evidence_found_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_hosted_evidence_found_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_hosted_evidence_found_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_hosted_evidence_found_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_hosted_evidence_found_receipts=pkt.get(
            "raster_hosted_evidence_found_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["hosted_opening_evidence_found_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_hosted_evidence_found_receipts=pkt.get(
            "raster_hosted_evidence_found_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_hosted_evidence_found_receipts=pkt.get(
            "raster_hosted_evidence_found_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_hosted_evidence_found_receipts"]) == 1


def test_hosted_opening_evidence_abstained_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_hosted_evidence_abstained"},
    )
    sanitised = cursor_hosted_opening_evidence_abstained_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_hosted_evidence_abstained_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_hosted_evidence_abstained_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_hosted_evidence_abstained_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_hosted_evidence_abstained_receipts=pkt.get(
            "raster_hosted_evidence_abstained_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["hosted_opening_evidence_abstained_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_hosted_evidence_abstained_receipts=pkt.get(
            "raster_hosted_evidence_abstained_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_hosted_evidence_abstained_receipts=pkt.get(
            "raster_hosted_evidence_abstained_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_hosted_evidence_abstained_receipts"]) == 1


def test_opening_provenance_shadow_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_opening_provenance_shadow"},
    )
    sanitised = cursor_opening_provenance_shadow_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_opening_provenance_shadow_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_opening_provenance_shadow_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_opening_provenance_shadow_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_opening_provenance_shadow_receipts=pkt.get(
            "raster_opening_provenance_shadow_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["opening_provenance_shadow_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_opening_provenance_shadow_receipts=pkt.get(
            "raster_opening_provenance_shadow_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_opening_provenance_shadow_receipts=pkt.get(
            "raster_opening_provenance_shadow_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_opening_provenance_shadow_receipts"]) == 1


def test_opening_deduction_readiness_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_opening_deduction_readiness"},
    )
    sanitised = cursor_opening_deduction_readiness_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_opening_deduction_readiness_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_opening_deduction_readiness_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_opening_deduction_readiness_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_opening_deduction_readiness_receipts=pkt.get(
            "raster_opening_deduction_readiness_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["opening_deduction_readiness_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_opening_deduction_readiness_receipts=pkt.get(
            "raster_opening_deduction_readiness_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_opening_deduction_readiness_receipts=pkt.get(
            "raster_opening_deduction_readiness_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_opening_deduction_readiness_receipts"]) == 1


def test_unwired_wall_net_area_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_unwired_wall_net_area"},
    )
    sanitised = cursor_unwired_wall_net_area_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unwired_wall_net_area_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unwired_wall_net_area_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unwired_wall_net_area_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unwired_wall_net_area_receipts=pkt.get(
            "raster_unwired_wall_net_area_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unwired_wall_net_area_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unwired_wall_net_area_receipts=pkt.get(
            "raster_unwired_wall_net_area_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unwired_wall_net_area_receipts=pkt.get(
            "raster_unwired_wall_net_area_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unwired_wall_net_area_receipts"]) == 1


def test_schedule_tag_deduction_is_not_hosted_span_not_unique_bind():
    receipts = (
        {"kind": "raster_schedule_tag_deduction"},
    )
    sanitised = cursor_schedule_tag_deduction_is_not_hosted_span(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_schedule_tag_deduction_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_schedule_tag_deduction_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_schedule_tag_deduction_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_schedule_tag_deduction_receipts=pkt.get(
            "raster_schedule_tag_deduction_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["schedule_tag_deduction_is_not_hosted_span"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_schedule_tag_deduction_receipts=pkt.get(
            "raster_schedule_tag_deduction_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_schedule_tag_deduction_receipts=pkt.get(
            "raster_schedule_tag_deduction_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_schedule_tag_deduction_receipts"]) == 1


def test_w7_hatch_span_unreconciled_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_w7_hatch_span_unreconciled"},
    )
    sanitised = cursor_w7_hatch_span_unreconciled_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w7_hatch_span_unreconciled_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w7_hatch_span_unreconciled_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w7_hatch_span_unreconciled_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w7_hatch_span_unreconciled_receipts=pkt.get(
            "raster_w7_hatch_span_unreconciled_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w7_hatch_span_unreconciled_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w7_hatch_span_unreconciled_receipts=pkt.get(
            "raster_w7_hatch_span_unreconciled_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w7_hatch_span_unreconciled_receipts=pkt.get(
            "raster_w7_hatch_span_unreconciled_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w7_hatch_span_unreconciled_receipts"]) == 1


def test_width_without_scale_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_width_without_scale"},
    )
    sanitised = cursor_width_without_scale_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_width_without_scale_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_width_without_scale_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_width_without_scale_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_width_without_scale_receipts=pkt.get(
            "raster_width_without_scale_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["width_without_scale_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_width_without_scale_receipts=pkt.get(
            "raster_width_without_scale_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_width_without_scale_receipts=pkt.get(
            "raster_width_without_scale_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_width_without_scale_receipts"]) == 1


def test_fill_hits_zero_is_not_wall_not_unique_bind():
    receipts = (
        {"kind": "raster_fill_hits_zero"},
    )
    sanitised = cursor_fill_hits_zero_is_not_wall(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_fill_hits_zero_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_fill_hits_zero_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_fill_hits_zero_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_fill_hits_zero_receipts=pkt.get(
            "raster_fill_hits_zero_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["fill_hits_zero_is_not_wall"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_fill_hits_zero_receipts=pkt.get(
            "raster_fill_hits_zero_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_fill_hits_zero_receipts=pkt.get(
            "raster_fill_hits_zero_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_fill_hits_zero_receipts"]) == 1


def test_new_shadow_opening_count_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_new_shadow_opening_count"},
    )
    sanitised = cursor_new_shadow_opening_count_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_new_shadow_opening_count_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_new_shadow_opening_count_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_new_shadow_opening_count_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_new_shadow_opening_count_receipts=pkt.get(
            "raster_new_shadow_opening_count_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["new_shadow_opening_count_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_new_shadow_opening_count_receipts=pkt.get(
            "raster_new_shadow_opening_count_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_new_shadow_opening_count_receipts=pkt.get(
            "raster_new_shadow_opening_count_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_new_shadow_opening_count_receipts"]) == 1


def test_candidate_multi_is_not_two_walls_not_unique_bind():
    receipts = (
        {"kind": "raster_candidate_multi"},
    )
    sanitised = cursor_candidate_multi_is_not_two_walls(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_candidate_multi_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_candidate_multi_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_candidate_multi_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_candidate_multi_receipts=pkt.get(
            "raster_candidate_multi_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["candidate_multi_is_not_two_walls"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_candidate_multi_receipts=pkt.get(
            "raster_candidate_multi_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_candidate_multi_receipts=pkt.get(
            "raster_candidate_multi_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_candidate_multi_receipts"]) == 1


def test_pt_band_pairs_are_not_thickness_not_unique_bind():
    receipts = (
        {"kind": "raster_pt_band_pair"},
    )
    sanitised = cursor_pt_band_pairs_are_not_thickness(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["thickness_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_pt_band_pair_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_pt_band_pair_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_pt_band_pair_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_pt_band_pair_receipts=pkt.get(
            "raster_pt_band_pair_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["pt_band_pairs_are_not_thickness"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_pt_band_pair_receipts=pkt.get(
            "raster_pt_band_pair_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_pt_band_pair_receipts=pkt.get(
            "raster_pt_band_pair_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_pt_band_pair_receipts"]) == 1


def test_gold_free_shadow_runner_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_gold_free_shadow"},
    )
    sanitised = cursor_gold_free_shadow_runner_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["shadow_compare_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_gold_free_shadow_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_gold_free_shadow_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_gold_free_shadow_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_gold_free_shadow_receipts=pkt.get(
            "raster_gold_free_shadow_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["gold_free_shadow_runner_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_gold_free_shadow_receipts=pkt.get(
            "raster_gold_free_shadow_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_gold_free_shadow_receipts=pkt.get(
            "raster_gold_free_shadow_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_gold_free_shadow_receipts"]) == 1


def test_canonical_wall_openings_stay_empty_not_unique_bind():
    receipts = (
        {"kind": "raster_canonical_wall_openings"},
    )
    sanitised = cursor_canonical_wall_openings_stay_empty(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["canonical_wall_openings_empty"] is True
    assert sanitised["openings_universe"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_canonical_wall_openings_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_canonical_wall_openings_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_canonical_wall_openings_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_canonical_wall_openings_receipts=pkt.get(
            "raster_canonical_wall_openings_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["canonical_wall_openings_stay_empty"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_canonical_wall_openings_receipts=pkt.get(
            "raster_canonical_wall_openings_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_canonical_wall_openings_receipts=pkt.get(
            "raster_canonical_wall_openings_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_canonical_wall_openings_receipts"]) == 1


def test_canonical_opening_takeoff_stays_false_not_unique_bind():
    receipts = (
        {"kind": "raster_canonical_opening_takeoff"},
    )
    sanitised = cursor_canonical_opening_takeoff_stays_false(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_canonical_opening_takeoff_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_canonical_opening_takeoff_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_canonical_opening_takeoff_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_canonical_opening_takeoff_receipts=pkt.get(
            "raster_canonical_opening_takeoff_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["canonical_opening_takeoff_stays_false"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_canonical_opening_takeoff_receipts=pkt.get(
            "raster_canonical_opening_takeoff_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_canonical_opening_takeoff_receipts=pkt.get(
            "raster_canonical_opening_takeoff_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_canonical_opening_takeoff_receipts"]) == 1


def test_gold_join_evaluator_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_gold_join_evaluator"},
    )
    sanitised = cursor_gold_join_evaluator_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["gold_join_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_gold_join_evaluator_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_gold_join_evaluator_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_gold_join_evaluator_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_gold_join_evaluator_receipts=pkt.get(
            "raster_gold_join_evaluator_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["gold_join_evaluator_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_gold_join_evaluator_receipts=pkt.get(
            "raster_gold_join_evaluator_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_gold_join_evaluator_receipts=pkt.get(
            "raster_gold_join_evaluator_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_gold_join_evaluator_receipts"]) == 1


def test_unsealed_shadow_bundle_is_not_gold_join_not_unique_bind():
    receipts = (
        {"kind": "raster_unsealed_shadow_bundle"},
    )
    sanitised = cursor_unsealed_shadow_bundle_is_not_gold_join(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["gold_join_permitted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unsealed_shadow_bundle_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unsealed_shadow_bundle_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unsealed_shadow_bundle_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unsealed_shadow_bundle_receipts=pkt.get(
            "raster_unsealed_shadow_bundle_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unsealed_shadow_bundle_is_not_gold_join"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unsealed_shadow_bundle_receipts=pkt.get(
            "raster_unsealed_shadow_bundle_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unsealed_shadow_bundle_receipts=pkt.get(
            "raster_unsealed_shadow_bundle_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unsealed_shadow_bundle_receipts"]) == 1


def test_abstained_quantity_drops_commercial_row_not_unique_bind():
    receipts = (
        {"kind": "raster_abstained_takeoff_row"},
    )
    sanitised = cursor_abstained_quantity_drops_commercial_row(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["commercial_row_dropped"] is True
    assert sanitised["commercial_publishable"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_abstained_takeoff_row_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_abstained_takeoff_row_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_abstained_takeoff_row_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_abstained_takeoff_row_receipts=pkt.get(
            "raster_abstained_takeoff_row_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["abstained_quantity_drops_commercial_row"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_abstained_takeoff_row_receipts=pkt.get(
            "raster_abstained_takeoff_row_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_abstained_takeoff_row_receipts=pkt.get(
            "raster_abstained_takeoff_row_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_abstained_takeoff_row_receipts"]) == 1


def test_compare_shadow_quantities_is_not_gold_not_unique_bind():
    receipts = (
        {"kind": "raster_compare_shadow_quantities"},
    )
    sanitised = cursor_compare_shadow_quantities_is_not_gold(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["gold_join_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_compare_shadow_quantities_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_compare_shadow_quantities_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_compare_shadow_quantities_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_compare_shadow_quantities_receipts=pkt.get(
            "raster_compare_shadow_quantities_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["compare_shadow_quantities_is_not_gold"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_compare_shadow_quantities_receipts=pkt.get(
            "raster_compare_shadow_quantities_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_compare_shadow_quantities_receipts=pkt.get(
            "raster_compare_shadow_quantities_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_compare_shadow_quantities_receipts"]) == 1


def test_migration_extract_pipeline_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_migration_extract_pipeline"},
    )
    sanitised = cursor_migration_extract_pipeline_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_migration_extract_pipeline_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_migration_extract_pipeline_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_migration_extract_pipeline_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_migration_extract_pipeline_receipts=pkt.get(
            "raster_migration_extract_pipeline_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["migration_extract_pipeline_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_migration_extract_pipeline_receipts=pkt.get(
            "raster_migration_extract_pipeline_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_migration_extract_pipeline_receipts=pkt.get(
            "raster_migration_extract_pipeline_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_migration_extract_pipeline_receipts"]) == 1


def test_opening_count_migration_gate_stays_new_shadow_not_unique_bind():
    receipts = (
        {"kind": "raster_opening_count_migration_gate"},
    )
    sanitised = cursor_opening_count_migration_gate_stays_new_shadow(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["authority_state"] == "new_shadow"
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_opening_count_migration_gate_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_opening_count_migration_gate_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_opening_count_migration_gate_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_opening_count_migration_gate_receipts=pkt.get(
            "raster_opening_count_migration_gate_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["opening_count_migration_gate_stays_new_shadow"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_opening_count_migration_gate_receipts=pkt.get(
            "raster_opening_count_migration_gate_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_opening_count_migration_gate_receipts=pkt.get(
            "raster_opening_count_migration_gate_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_opening_count_migration_gate_receipts"]) == 1


def test_later_boundary_does_not_promote_not_unique_bind():
    receipts = (
        {"kind": "raster_later_boundary"},
    )
    sanitised = cursor_later_boundary_does_not_promote(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["earlier_boundary_promoted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_later_boundary_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_later_boundary_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_later_boundary_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_later_boundary_receipts=pkt.get(
            "raster_later_boundary_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["later_boundary_does_not_promote"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_later_boundary_receipts=pkt.get(
            "raster_later_boundary_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_later_boundary_receipts=pkt.get(
            "raster_later_boundary_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_later_boundary_receipts"]) == 1


def test_unreviewed_ai_row_is_not_estimator_review_not_unique_bind():
    receipts = (
        {"kind": "raster_unreviewed_ai_row"},
    )
    sanitised = cursor_unreviewed_ai_row_is_not_estimator_review(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["estimator_reviewed"] is False
    assert sanitised["commercial_publishable"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unreviewed_ai_row_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unreviewed_ai_row_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unreviewed_ai_row_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unreviewed_ai_row_receipts=pkt.get(
            "raster_unreviewed_ai_row_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unreviewed_ai_row_is_not_estimator_review"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unreviewed_ai_row_receipts=pkt.get(
            "raster_unreviewed_ai_row_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unreviewed_ai_row_receipts=pkt.get(
            "raster_unreviewed_ai_row_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unreviewed_ai_row_receipts"]) == 1


def test_frozen_provider_output_is_not_firm_not_unique_bind():
    receipts = (
        {"kind": "raster_frozen_provider_output"},
    )
    sanitised = cursor_frozen_provider_output_is_not_firm(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["fingerprint_is_not_firm"] is True
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_frozen_provider_output_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_frozen_provider_output_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_frozen_provider_output_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_frozen_provider_output_receipts=pkt.get(
            "raster_frozen_provider_output_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["frozen_provider_output_is_not_firm"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_frozen_provider_output_receipts=pkt.get(
            "raster_frozen_provider_output_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_frozen_provider_output_receipts=pkt.get(
            "raster_frozen_provider_output_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_frozen_provider_output_receipts"]) == 1


def test_eligibility_decision_is_not_gold_not_unique_bind():
    receipts = (
        {"kind": "raster_eligibility_decision"},
    )
    sanitised = cursor_eligibility_decision_is_not_gold(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["gold_join_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_eligibility_decision_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_eligibility_decision_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_eligibility_decision_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_eligibility_decision_receipts=pkt.get(
            "raster_eligibility_decision_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["eligibility_decision_is_not_gold"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_eligibility_decision_receipts=pkt.get(
            "raster_eligibility_decision_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_eligibility_decision_receipts=pkt.get(
            "raster_eligibility_decision_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_eligibility_decision_receipts"]) == 1


def test_extract_after_seal_is_rejected_not_unique_bind():
    receipts = (
        {"kind": "raster_extract_after_seal"},
    )
    sanitised = cursor_extract_after_seal_is_rejected(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["reextract_possible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_extract_after_seal_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_extract_after_seal_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_extract_after_seal_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_extract_after_seal_receipts=pkt.get(
            "raster_extract_after_seal_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["extract_after_seal_is_rejected"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_extract_after_seal_receipts=pkt.get(
            "raster_extract_after_seal_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_extract_after_seal_receipts=pkt.get(
            "raster_extract_after_seal_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_extract_after_seal_receipts"]) == 1


def test_legacy_envelope_is_not_wall_identity_not_unique_bind():
    receipts = (
        {"kind": "raster_legacy_envelope"},
    )
    sanitised = cursor_legacy_envelope_is_not_wall_identity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_legacy_envelope_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_legacy_envelope_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_legacy_envelope_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_legacy_envelope_receipts=pkt.get(
            "raster_legacy_envelope_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["legacy_envelope_is_not_wall_identity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_legacy_envelope_receipts=pkt.get(
            "raster_legacy_envelope_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_legacy_envelope_receipts=pkt.get(
            "raster_legacy_envelope_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_legacy_envelope_receipts"]) == 1


def test_room_face_takeoff_is_not_second_graph_not_unique_bind():
    receipts = (
        {"kind": "raster_room_face_takeoff"},
    )
    sanitised = cursor_room_face_takeoff_is_not_second_graph(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["second_room_graph"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_room_face_takeoff_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_room_face_takeoff_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_room_face_takeoff_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_room_face_takeoff_receipts=pkt.get(
            "raster_room_face_takeoff_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["room_face_takeoff_is_not_second_graph"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_room_face_takeoff_receipts=pkt.get(
            "raster_room_face_takeoff_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_room_face_takeoff_receipts=pkt.get(
            "raster_room_face_takeoff_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_room_face_takeoff_receipts"]) == 1


def test_analyse_pdf_page_is_not_scale_not_unique_bind():
    receipts = (
        {"kind": "raster_analyse_pdf_page"},
    )
    sanitised = cursor_analyse_pdf_page_is_not_scale(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["scale_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_analyse_pdf_page_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_analyse_pdf_page_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_analyse_pdf_page_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_analyse_pdf_page_receipts=pkt.get(
            "raster_analyse_pdf_page_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["analyse_pdf_page_is_not_scale"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_analyse_pdf_page_receipts=pkt.get(
            "raster_analyse_pdf_page_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_analyse_pdf_page_receipts=pkt.get(
            "raster_analyse_pdf_page_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_analyse_pdf_page_receipts"]) == 1


def test_ghosts_are_not_deleted_not_unique_bind():
    receipts = (
        {"kind": "raster_ghost_retention"},
    )
    sanitised = cursor_ghosts_are_not_deleted(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["candidates_deleted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_ghost_retention_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_ghost_retention_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_ghost_retention_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_ghost_retention_receipts=pkt.get(
            "raster_ghost_retention_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["ghosts_are_not_deleted"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_ghost_retention_receipts=pkt.get(
            "raster_ghost_retention_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_ghost_retention_receipts=pkt.get(
            "raster_ghost_retention_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_ghost_retention_receipts"]) == 1


def test_page_units_have_no_identity_not_unique_bind():
    receipts = (
        {"kind": "raster_page_unit"},
    )
    sanitised = cursor_page_units_have_no_identity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["identity_authority"] is False
    assert sanitised["page_units_only"] is True
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_page_unit_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_page_unit_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_page_unit_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_page_unit_receipts=pkt.get(
            "raster_page_unit_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["page_units_have_no_identity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_page_unit_receipts=pkt.get(
            "raster_page_unit_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_page_unit_receipts=pkt.get(
            "raster_page_unit_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_page_unit_receipts"]) == 1


def test_provisional_is_never_corroborated_not_unique_bind():
    receipts = (
        {"kind": "raster_provisional_authority"},
    )
    sanitised = cursor_provisional_is_never_corroborated(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["corroborated"] is False
    assert sanitised["provisional_promoted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_provisional_authority_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_provisional_authority_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_provisional_authority_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_provisional_authority_receipts=pkt.get(
            "raster_provisional_authority_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["provisional_is_never_corroborated"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_provisional_authority_receipts=pkt.get(
            "raster_provisional_authority_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_provisional_authority_receipts=pkt.get(
            "raster_provisional_authority_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_provisional_authority_receipts"]) == 1


def test_dropped_graphic_state_is_not_reconstructed_not_unique_bind():
    receipts = (
        {"kind": "raster_dropped_graphic_state"},
    )
    sanitised = cursor_dropped_graphic_state_is_not_reconstructed(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["graphic_state_reconstructed"] is False
    assert sanitised["invented_geometry"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_dropped_graphic_state_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_dropped_graphic_state_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_dropped_graphic_state_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_dropped_graphic_state_receipts=pkt.get(
            "raster_dropped_graphic_state_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["dropped_graphic_state_is_not_reconstructed"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_dropped_graphic_state_receipts=pkt.get(
            "raster_dropped_graphic_state_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_dropped_graphic_state_receipts=pkt.get(
            "raster_dropped_graphic_state_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_dropped_graphic_state_receipts"]) == 1


def test_ambiguous_room_label_binds_none_not_unique_bind():
    receipts = (
        {"kind": "raster_ambiguous_room_label"},
    )
    sanitised = cursor_ambiguous_room_label_binds_none(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["label_bound"] is False
    assert sanitised["first_match_selected"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_ambiguous_room_label_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_ambiguous_room_label_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_ambiguous_room_label_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_ambiguous_room_label_receipts=pkt.get(
            "raster_ambiguous_room_label_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["ambiguous_room_label_binds_none"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_ambiguous_room_label_receipts=pkt.get(
            "raster_ambiguous_room_label_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_ambiguous_room_label_receipts=pkt.get(
            "raster_ambiguous_room_label_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_ambiguous_room_label_receipts"]) == 1


def test_two_texts_in_one_room_must_abstain_not_unique_bind():
    receipts = (
        {"kind": "raster_two_texts_in_room"},
    )
    sanitised = cursor_two_texts_in_one_room_must_abstain(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["label_bound"] is False
    assert sanitised["competing_texts_resolved"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_two_texts_in_room_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_two_texts_in_room_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_two_texts_in_room_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_two_texts_in_room_receipts=pkt.get(
            "raster_two_texts_in_room_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["two_texts_in_one_room_must_abstain"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_two_texts_in_room_receipts=pkt.get(
            "raster_two_texts_in_room_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_two_texts_in_room_receipts=pkt.get(
            "raster_two_texts_in_room_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_two_texts_in_room_receipts"]) == 1


def test_w10_review_state_is_never_confirmed_not_unique_bind():
    receipts = (
        {"kind": "raster_w10_review_state"},
    )
    sanitised = cursor_w10_review_state_is_never_confirmed(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["review_state_confirmed"] is False
    assert sanitised["floor_area_published"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w10_review_state_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w10_review_state_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w10_review_state_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w10_review_state_receipts=pkt.get(
            "raster_w10_review_state_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w10_review_state_is_never_confirmed"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w10_review_state_receipts=pkt.get(
            "raster_w10_review_state_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w10_review_state_receipts=pkt.get(
            "raster_w10_review_state_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w10_review_state_receipts"]) == 1


def test_three_room_wall_is_not_adjacency_not_unique_bind():
    receipts = (
        {"kind": "raster_three_room_wall"},
    )
    sanitised = cursor_three_room_wall_is_not_adjacency(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["adjacency_emitted"] is False
    assert sanitised["interior_exterior_resolved"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_three_room_wall_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_three_room_wall_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_three_room_wall_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_three_room_wall_receipts=pkt.get(
            "raster_three_room_wall_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["three_room_wall_is_not_adjacency"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_three_room_wall_receipts=pkt.get(
            "raster_three_room_wall_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_three_room_wall_receipts=pkt.get(
            "raster_three_room_wall_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_three_room_wall_receipts"]) == 1


def test_diagnostic_harness_is_not_wall_truth_not_unique_bind():
    receipts = (
        {"kind": "raster_diagnostic_harness"},
    )
    sanitised = cursor_diagnostic_harness_is_not_wall_truth(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["true_wall_labelled"] is False
    assert sanitised["false_wall_labelled"] is False
    assert sanitised["noise_wall_labelled"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_diagnostic_harness_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_diagnostic_harness_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_diagnostic_harness_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_diagnostic_harness_receipts=pkt.get(
            "raster_diagnostic_harness_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["diagnostic_harness_is_not_wall_truth"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_diagnostic_harness_receipts=pkt.get(
            "raster_diagnostic_harness_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_diagnostic_harness_receipts=pkt.get(
            "raster_diagnostic_harness_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_diagnostic_harness_receipts"]) == 1


def test_entity_evidence_requires_matching_id_not_unique_bind():
    receipts = (
        {"kind": "raster_entity_evidence"},
    )
    sanitised = cursor_entity_evidence_requires_matching_id(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["mismatched_entity_id_accepted"] is False
    assert sanitised["identity_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_entity_evidence_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_entity_evidence_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_entity_evidence_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_entity_evidence_receipts=pkt.get(
            "raster_entity_evidence_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["entity_evidence_requires_matching_id"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_entity_evidence_receipts=pkt.get(
            "raster_entity_evidence_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_entity_evidence_receipts=pkt.get(
            "raster_entity_evidence_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_entity_evidence_receipts"]) == 1


def test_w2_has_no_metres_or_thickness_not_unique_bind():
    receipts = (
        {"kind": "raster_w2_page_point"},
    )
    sanitised = cursor_w2_has_no_metres_or_thickness(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["metres_issued"] is False
    assert sanitised["thickness_issued"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w2_page_point_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w2_page_point_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w2_page_point_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w2_page_point_receipts=pkt.get(
            "raster_w2_page_point_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w2_has_no_metres_or_thickness"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w2_page_point_receipts=pkt.get(
            "raster_w2_page_point_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w2_page_point_receipts=pkt.get(
            "raster_w2_page_point_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w2_page_point_receipts"]) == 1


def test_empty_or_nonfinite_id_is_rejected_not_unique_bind():
    receipts = (
        {"kind": "raster_empty_id"},
    )
    sanitised = cursor_empty_or_nonfinite_id_is_rejected(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["empty_id_accepted"] is False
    assert sanitised["nonfinite_id_accepted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_empty_id_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_empty_id_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_empty_id_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_empty_id_receipts=pkt.get(
            "raster_empty_id_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["empty_or_nonfinite_id_is_rejected"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_empty_id_receipts=pkt.get(
            "raster_empty_id_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_empty_id_receipts=pkt.get(
            "raster_empty_id_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_empty_id_receipts"]) == 1


def test_quantity_evidence_requires_stable_contract_id_not_unique_bind():
    receipts = (
        {"kind": "raster_stable_contract"},
    )
    sanitised = cursor_quantity_evidence_requires_stable_contract_id(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["guessed_contract_id"] is False
    assert sanitised["quantity_without_contract"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_stable_contract_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_stable_contract_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_stable_contract_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_stable_contract_receipts=pkt.get(
            "raster_stable_contract_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["quantity_evidence_requires_stable_contract_id"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_stable_contract_receipts=pkt.get(
            "raster_stable_contract_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_stable_contract_receipts=pkt.get(
            "raster_stable_contract_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_stable_contract_receipts"]) == 1


def test_viewport_bbox_is_never_inferred_not_unique_bind():
    receipts = (
        {"kind": "raster_viewport_bbox"},
    )
    sanitised = cursor_viewport_bbox_is_never_inferred(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["bbox_inferred"] is False
    assert sanitised["spatial_authority"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_viewport_bbox_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_viewport_bbox_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_viewport_bbox_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_viewport_bbox_receipts=pkt.get(
            "raster_viewport_bbox_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["viewport_bbox_is_never_inferred"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_viewport_bbox_receipts=pkt.get(
            "raster_viewport_bbox_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_viewport_bbox_receipts=pkt.get(
            "raster_viewport_bbox_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_viewport_bbox_receipts"]) == 1


def test_allow_derived_is_off_by_default_not_unique_bind():
    receipts = (
        {"kind": "raster_allow_derived"},
    )
    sanitised = cursor_allow_derived_is_off_by_default(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["derived_viewport_enabled"] is False
    assert sanitised["derived_is_firm"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_allow_derived_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_allow_derived_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_allow_derived_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_allow_derived_receipts=pkt.get(
            "raster_allow_derived_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["allow_derived_is_off_by_default"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_allow_derived_receipts=pkt.get(
            "raster_allow_derived_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_allow_derived_receipts=pkt.get(
            "raster_allow_derived_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_allow_derived_receipts"]) == 1


def test_w9_does_not_decide_wall_truth_not_unique_bind():
    receipts = (
        {"kind": "raster_w9_reconciliation"},
    )
    sanitised = cursor_w9_does_not_decide_wall_truth(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["wall_truth_decided"] is False
    assert sanitised["inputs_mutated"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w9_reconciliation_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w9_reconciliation_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w9_reconciliation_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w9_reconciliation_receipts=pkt.get(
            "raster_w9_reconciliation_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w9_does_not_decide_wall_truth"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w9_reconciliation_receipts=pkt.get(
            "raster_w9_reconciliation_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w9_reconciliation_receipts=pkt.get(
            "raster_w9_reconciliation_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w9_reconciliation_receipts"]) == 1


def test_w4_double_line_pairing_is_not_attempted_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_double_line"},
    )
    sanitised = cursor_w4_double_line_pairing_is_not_attempted(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["pairing_attempted"] is False
    assert sanitised["thickness_from_pair"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_double_line_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_double_line_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_double_line_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_double_line_receipts=pkt.get(
            "raster_w4_double_line_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_double_line_pairing_is_not_attempted"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_double_line_receipts=pkt.get(
            "raster_w4_double_line_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_double_line_receipts=pkt.get(
            "raster_w4_double_line_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_double_line_receipts"]) == 1


def test_unused_room_label_stays_unbound_not_unique_bind():
    receipts = (
        {"kind": "raster_unused_room_label"},
    )
    sanitised = cursor_unused_room_label_stays_unbound(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["label_bound"] is False
    assert sanitised["nearest_room_selected"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_unused_room_label_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_unused_room_label_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_unused_room_label_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_unused_room_label_receipts=pkt.get(
            "raster_unused_room_label_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["unused_room_label_stays_unbound"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_unused_room_label_receipts=pkt.get(
            "raster_unused_room_label_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_unused_room_label_receipts=pkt.get(
            "raster_unused_room_label_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_unused_room_label_receipts"]) == 1


def test_fill_hatch_evidence_is_unavailable_not_unique_bind():
    receipts = (
        {"kind": "raster_fill_hatch_unavailable"},
    )
    sanitised = cursor_fill_hatch_evidence_is_unavailable(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["fill_hatch_attached"] is False
    assert sanitised["hatch_is_wall"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_fill_hatch_unavailable_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_fill_hatch_unavailable_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_fill_hatch_unavailable_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_fill_hatch_unavailable_receipts=pkt.get(
            "raster_fill_hatch_unavailable_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["fill_hatch_evidence_is_unavailable"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_fill_hatch_unavailable_receipts=pkt.get(
            "raster_fill_hatch_unavailable_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_fill_hatch_unavailable_receipts=pkt.get(
            "raster_fill_hatch_unavailable_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_fill_hatch_unavailable_receipts"]) == 1


def test_w5_label_stays_empty_not_unique_bind():
    receipts = (
        {"kind": "raster_w5_empty_label"},
    )
    sanitised = cursor_w5_label_stays_empty(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["label_minted"] is False
    assert sanitised["floor_area_m2_issued"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w5_empty_label_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w5_empty_label_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w5_empty_label_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w5_empty_label_receipts=pkt.get(
            "raster_w5_empty_label_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w5_label_stays_empty"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w5_empty_label_receipts=pkt.get(
            "raster_w5_empty_label_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w5_empty_label_receipts=pkt.get(
            "raster_w5_empty_label_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w5_empty_label_receipts"]) == 1


def test_diagnostic_payload_omits_machine_identity_not_unique_bind():
    receipts = (
        {"kind": "raster_diagnostic_payload"},
    )
    sanitised = cursor_diagnostic_payload_omits_machine_identity(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["timestamps_included"] is False
    assert sanitised["machine_paths_included"] is False
    assert sanitised["user_names_included"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_diagnostic_payload_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_diagnostic_payload_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_diagnostic_payload_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_diagnostic_payload_receipts=pkt.get(
            "raster_diagnostic_payload_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["diagnostic_payload_omits_machine_identity"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_diagnostic_payload_receipts=pkt.get(
            "raster_diagnostic_payload_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_diagnostic_payload_receipts=pkt.get(
            "raster_diagnostic_payload_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_diagnostic_payload_receipts"]) == 1


def test_w4_metres_stay_null_until_owned_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_metres_null"},
    )
    sanitised = cursor_w4_metres_stay_null_until_owned(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["length_m_issued"] is False
    assert sanitised["thickness_m_issued"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_metres_null_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_metres_null_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_metres_null_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_metres_null_receipts=pkt.get(
            "raster_w4_metres_null_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_metres_stay_null_until_owned"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_metres_null_receipts=pkt.get(
            "raster_w4_metres_null_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_metres_null_receipts=pkt.get(
            "raster_w4_metres_null_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_metres_null_receipts"]) == 1


def test_w4_representation_is_single_line_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_representation"},
    )
    sanitised = cursor_w4_representation_is_single_line(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["representation_is_double_line"] is False
    assert sanitised["double_line_pairing_attempted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_representation_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_representation_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_representation_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_representation_receipts=pkt.get(
            "raster_w4_representation_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_representation_is_single_line"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_representation_receipts=pkt.get(
            "raster_w4_representation_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_representation_receipts=pkt.get(
            "raster_w4_representation_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_representation_receipts"]) == 1


def test_w4_interior_exterior_stays_unresolved_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_interior_exterior"},
    )
    sanitised = cursor_w4_interior_exterior_stays_unresolved(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["interior_classified"] is False
    assert sanitised["exterior_classified"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_interior_exterior_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_interior_exterior_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_interior_exterior_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_interior_exterior_receipts=pkt.get(
            "raster_w4_interior_exterior_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_interior_exterior_stays_unresolved"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_interior_exterior_receipts=pkt.get(
            "raster_w4_interior_exterior_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_interior_exterior_receipts=pkt.get(
            "raster_w4_interior_exterior_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_interior_exterior_receipts"]) == 1


def test_w7_hosted_status_is_not_reachable_not_unique_bind():
    receipts = (
        {"kind": "raster_w7_hosted_unreachable"},
    )
    sanitised = cursor_w7_hosted_status_is_not_reachable(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["hosted_status_reachable"] is False
    assert sanitised["host_picked"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w7_hosted_unreachable_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w7_hosted_unreachable_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w7_hosted_unreachable_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w7_hosted_unreachable_receipts=pkt.get(
            "raster_w7_hosted_unreachable_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w7_hosted_status_is_not_reachable"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w7_hosted_unreachable_receipts=pkt.get(
            "raster_w7_hosted_unreachable_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w7_hosted_unreachable_receipts=pkt.get(
            "raster_w7_hosted_unreachable_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w7_hosted_unreachable_receipts"]) == 1


def test_w5_duplicate_polygons_are_collapsed_not_deleted_not_unique_bind():
    receipts = (
        {"kind": "raster_w5_duplicate_polygon"},
    )
    sanitised = cursor_w5_duplicate_polygons_are_collapsed_not_deleted(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["polygon_deleted"] is False
    assert sanitised["candidate_dropped"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w5_duplicate_polygon_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w5_duplicate_polygon_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w5_duplicate_polygon_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w5_duplicate_polygon_receipts=pkt.get(
            "raster_w5_duplicate_polygon_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w5_duplicate_polygons_are_collapsed_not_deleted"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w5_duplicate_polygon_receipts=pkt.get(
            "raster_w5_duplicate_polygon_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w5_duplicate_polygon_receipts=pkt.get(
            "raster_w5_duplicate_polygon_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w5_duplicate_polygon_receipts"]) == 1


def test_w4_merge_only_through_continues_as_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_continues_as"},
    )
    sanitised = cursor_w4_merge_only_through_continues_as(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["merged_across_l_corner"] is False
    assert sanitised["merged_across_endpoint"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_continues_as_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_continues_as_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_continues_as_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_continues_as_receipts=pkt.get(
            "raster_w4_continues_as_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_merge_only_through_continues_as"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_continues_as_receipts=pkt.get(
            "raster_w4_continues_as_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_continues_as_receipts=pkt.get(
            "raster_w4_continues_as_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_continues_as_receipts"]) == 1


def test_w6_interior_exterior_from_room_count_not_unique_bind():
    receipts = (
        {"kind": "raster_w6_interior_exterior"},
    )
    sanitised = cursor_w6_interior_exterior_from_room_count(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["guessed_interior_exterior"] is False
    assert sanitised["three_room_adjacency_emitted"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w6_interior_exterior_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w6_interior_exterior_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w6_interior_exterior_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w6_interior_exterior_receipts=pkt.get(
            "raster_w6_interior_exterior_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w6_interior_exterior_from_room_count"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w6_interior_exterior_receipts=pkt.get(
            "raster_w6_interior_exterior_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w6_interior_exterior_receipts=pkt.get(
            "raster_w6_interior_exterior_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w6_interior_exterior_receipts"]) == 1


def test_w4_status_stays_candidate_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_status_candidate"},
    )
    sanitised = cursor_w4_status_stays_candidate(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["status_promoted"] is False
    assert sanitised["existence_from_status"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_status_candidate_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_status_candidate_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_status_candidate_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_status_candidate_receipts=pkt.get(
            "raster_w4_status_candidate_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_status_stays_candidate"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_status_candidate_receipts=pkt.get(
            "raster_w4_status_candidate_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_status_candidate_receipts=pkt.get(
            "raster_w4_status_candidate_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_status_candidate_receipts"]) == 1


def test_w5_area_is_page_pts2_only_not_unique_bind():
    receipts = (
        {"kind": "raster_w5_page_pts2"},
    )
    sanitised = cursor_w5_area_is_page_pts2_only(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["metres_from_page_pts2"] is False
    assert sanitised["floor_area_m2_issued"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w5_page_pts2_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w5_page_pts2_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w5_page_pts2_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w5_page_pts2_receipts=pkt.get(
            "raster_w5_page_pts2_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w5_area_is_page_pts2_only"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w5_page_pts2_receipts=pkt.get(
            "raster_w5_page_pts2_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w5_page_pts2_receipts=pkt.get(
            "raster_w5_page_pts2_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w5_page_pts2_receipts"]) == 1


def test_diagnostic_json_is_canonical_contract_not_unique_bind():
    receipts = (
        {"kind": "raster_diagnostic_canonical_json"},
    )
    sanitised = cursor_diagnostic_json_is_canonical_contract(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["unsorted_keys"] is False
    assert sanitised["unrounded_floats"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_diagnostic_canonical_json_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_diagnostic_canonical_json_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_diagnostic_canonical_json_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_diagnostic_canonical_json_receipts=pkt.get(
            "raster_diagnostic_canonical_json_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["diagnostic_json_is_canonical_contract"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_diagnostic_canonical_json_receipts=pkt.get(
            "raster_diagnostic_canonical_json_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_diagnostic_canonical_json_receipts=pkt.get(
            "raster_diagnostic_canonical_json_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_diagnostic_canonical_json_receipts"]) == 1


def test_w8_does_not_reuse_attach_room_labels_not_unique_bind():
    receipts = (
        {"kind": "raster_w8_attach_labels"},
    )
    sanitised = cursor_w8_does_not_reuse_attach_room_labels(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["first_match_selected"] is False
    assert sanitised["attach_room_labels_reused"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w8_attach_labels_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w8_attach_labels_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w8_attach_labels_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w8_attach_labels_receipts=pkt.get(
            "raster_w8_attach_labels_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w8_does_not_reuse_attach_room_labels"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w8_attach_labels_receipts=pkt.get(
            "raster_w8_attach_labels_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w8_attach_labels_receipts=pkt.get(
            "raster_w8_attach_labels_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w8_attach_labels_receipts"]) == 1


def test_w4_non_simple_chain_uses_fallback_ordering_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_non_simple_chain"},
    )
    sanitised = cursor_w4_non_simple_chain_uses_fallback_ordering(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["chain_deleted"] is False
    assert sanitised["guessed_ordering"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_non_simple_chain_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_non_simple_chain_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_non_simple_chain_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_non_simple_chain_receipts=pkt.get(
            "raster_w4_non_simple_chain_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_non_simple_chain_uses_fallback_ordering"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_non_simple_chain_receipts=pkt.get(
            "raster_w4_non_simple_chain_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_non_simple_chain_receipts=pkt.get(
            "raster_w4_non_simple_chain_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_non_simple_chain_receipts"]) == 1


def test_w5_unbounded_exterior_is_excluded_not_unique_bind():
    receipts = (
        {"kind": "raster_w5_unbounded_exterior"},
    )
    sanitised = cursor_w5_unbounded_exterior_is_excluded(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["exterior_as_room"] is False
    assert sanitised["unbounded_face_kept"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w5_unbounded_exterior_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w5_unbounded_exterior_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w5_unbounded_exterior_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w5_unbounded_exterior_receipts=pkt.get(
            "raster_w5_unbounded_exterior_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w5_unbounded_exterior_is_excluded"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w5_unbounded_exterior_receipts=pkt.get(
            "raster_w5_unbounded_exterior_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w5_unbounded_exterior_receipts=pkt.get(
            "raster_w5_unbounded_exterior_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w5_unbounded_exterior_receipts"]) == 1


def test_w4_chain_extension_blocked_is_recorded_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_chain_blocked"},
    )
    sanitised = cursor_w4_chain_extension_blocked_is_recorded(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["blocked_edge_deleted"] is False
    assert sanitised["guessed_extension"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_chain_blocked_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_chain_blocked_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_chain_blocked_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_chain_blocked_receipts=pkt.get(
            "raster_w4_chain_blocked_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_chain_extension_blocked_is_recorded"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_chain_blocked_receipts=pkt.get(
            "raster_w4_chain_blocked_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_chain_blocked_receipts=pkt.get(
            "raster_w4_chain_blocked_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_chain_blocked_receipts"]) == 1


def test_w10_ids_are_reused_verbatim_not_unique_bind():
    receipts = (
        {"kind": "raster_w10_id_reuse"},
    )
    sanitised = cursor_w10_ids_are_reused_verbatim(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["ids_rehashed"] is False
    assert sanitised["canonical_id_invented"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w10_id_reuse_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w10_id_reuse_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w10_id_reuse_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w10_id_reuse_receipts=pkt.get(
            "raster_w10_id_reuse_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w10_ids_are_reused_verbatim"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w10_id_reuse_receipts=pkt.get(
            "raster_w10_id_reuse_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w10_id_reuse_receipts=pkt.get(
            "raster_w10_id_reuse_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w10_id_reuse_receipts"]) == 1


def test_w4_thickness_authority_stays_provisional_not_unique_bind():
    receipts = (
        {"kind": "raster_w4_thickness_provisional"},
    )
    sanitised = cursor_w4_thickness_authority_stays_provisional(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["thickness_authority_firm"] is False
    assert sanitised["thickness_from_pairing"] is False
    assert sanitised["measurement_authorized"] is False
    assert len(sanitised["raster_w4_thickness_provisional_receipts"]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "raster_w4_thickness_provisional_receipts": list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt["raster_w4_thickness_provisional_receipts"]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        raster_w4_thickness_provisional_receipts=pkt.get(
            "raster_w4_thickness_provisional_receipts"
        ),
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["w4_thickness_authority_stays_provisional"] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        raster_w4_thickness_provisional_receipts=pkt.get(
            "raster_w4_thickness_provisional_receipts"
        ),
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        raster_w4_thickness_provisional_receipts=pkt.get(
            "raster_w4_thickness_provisional_receipts"
        ),
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied["raster_w4_thickness_provisional_receipts"]) == 1


def test_target_box_is_never_a_physical_room_polygon():
    walls = ((0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0))
    box = (1.0, 1.0, 4.0, 3.0)
    receipt = cursor_target_box_is_not_room_polygon(
        wall_bounded_polygon_pdf_pts=walls,
        target_box_pdf_pts=box,
    )
    assert receipt["room_polygon_pdf_pts"] == [(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)]
    assert receipt["target_box_used_as_room_polygon"] is False
    assert receipt["skip_register_rcp_with_target_box"] is True
    empty = cursor_target_box_is_not_room_polygon(target_box_pdf_pts=box)
    assert empty["room_polygon_pdf_pts"] is None
    assert empty["target_box_used_as_room_polygon"] is False


def test_extractor_class_source_does_not_embed_wall_topology_isolation_token():
    import inspect
    from pb_planreader_pdf_extractor import GenericPlanReaderExtractor

    source = inspect.getsource(GenericPlanReaderExtractor)
    assert "typed_negative" not in source


def test_fitz_document_drop_in_keeps_all_pages_when_roles_cannot_skip():
    doc = fitz.open()
    doc.new_page()
    kept = cursor_decoded_pages_for_plan_finish_scope_from_fitz(doc, (1,))
    assert kept == (1,)
    doc.close()


def test_cu30_sidecar_consume_helper_does_not_need_max_tracer():
    empty = cursor_cu30_canonical_handoff_from_carrier(None)
    assert empty["sidecars"] == ()
    assert empty["measurement_authorized"] is False
    assert empty["max_tracer_unread"] is True
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_canonical_handoff_live = {
        "status": "candidate",
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    "plan_sheet_mm_dimension_tokens": (
                        {"text": "4000", "bbox": [1.0, 2.0, 3.0, 4.0]},
                    ),
                },
            },
        ),
        "mutates_canonical_walls_openings_rooms": False,
    }
    source = type("Source", (), {})()
    source._extractor = extractor
    from_source = cursor_cu30_canonical_handoff_from_carrier(source)
    assert from_source["status"] == "candidate"
    assert len(from_source["sidecars"]) == 1
    assert from_source["measurement_authorized"] is False
    floors = type("Floors", (), {})()
    floors.floors = (type("Floor", (), {})(),)
    cursor_attach_cu30_canonical_handoff(floors, from_source)
    cursor_attach_cu30_canonical_handoff(floors.floors[0], from_source)
    from_floors = cursor_cu30_canonical_handoff_from_carrier(floors)
    assert len(from_floors["sidecars"]) == 1
    tokens = cursor_cu30_mm_tokens_from_carrier(floors)
    assert tokens[0]["text"] == "4000"
    assert tokens[0]["paired_section_box"] is False
    assert tokens[0]["scale_authority"] is False
    assert tokens[0]["measurement_authorized"] is False
    blocked = cursor_attach_cu30_canonical_handoff(object(), from_source)
    assert blocked is not None
    claim = type("Claim", (), {})()
    claim.canonical_floors = floors
    from_claim = cursor_cu30_canonical_handoff_from_carrier(claim)
    assert len(from_claim["sidecars"]) == 1


def _parent_wall(
    wall_id,
    *,
    members=(),
    centerline=(),
    role="internal_finished_wall_face",
    resolved=True,
    page_id="1",
):
    from types import SimpleNamespace

    return SimpleNamespace(
        canonical_wall_id=wall_id,
        member_wall_candidate_ids=members,
        plan_members=(SimpleNamespace(centerline_pts=centerline),) if centerline else (),
        role=role,
        physical_identity_resolved=resolved,
        document_id="doc",
        revision_id="rev",
        source_sha256="a" * 64,
        snapshot_id="snap",
        page_id=page_id,
    )


def _parent_room(*, bounding=(), canonical=(), complete=False, polygon=(), page_id="1"):
    from types import SimpleNamespace

    return SimpleNamespace(
        canonical_room_id="room-1",
        physical_room_id="room-1",
        bounding_wall_ids=bounding,
        bounding_wall_candidate_ids=(),
        canonical_bounding_wall_ids=canonical,
        wall_relationships_complete=complete,
        polygon_pdf_pts=polygon,
        document_id="doc",
        revision_id="rev",
        source_sha256="a" * 64,
        snapshot_id="snap",
        page_id=page_id,
    )


def test_parent_bounding_walls_recover_from_candidate_map_and_polygon_edges():
    from pb_live_canonical_floor_surface import floor_finish_boundary_wall_failure

    rectangle = (
        (0.0, 0.0),
        (10.0, 0.0),
        (10.0, 8.0),
        (0.0, 8.0),
    )
    mapped_walls = (
        _parent_wall("cw1", members=("raw-a",)),
        _parent_wall("cw2", members=("raw-b",)),
        _parent_wall("cw3", members=("raw-c",)),
        _parent_wall("cw4", members=("raw-d",)),
    )
    mapped_room = _parent_room(bounding=("raw-a", "raw-b", "raw-c", "raw-d"), polygon=rectangle)
    mapped = cursor_recover_authenticated_parent_bounding_walls(mapped_room, mapped_walls)
    assert mapped["recovered"] is True
    assert mapped["canonical_bounding_wall_ids"] == ("cw1", "cw2", "cw3", "cw4")
    assert mapped["wall_relationships_complete"] is True
    assert mapped["floor_finish_boundary_wall_failure"] is None
    assert mapped["skip_unique_bind"] is False
    assert mapped["measurement_authorized"] is False
    assert mapped["commercial_publishable"] is False
    assert mapped["unique_floor_mark_bind_allowed"] is False
    from types import SimpleNamespace
    cursor_apply_authenticated_parent_bounding_walls_to_claim(
        SimpleNamespace(
            canonical_rooms=(mapped_room,),
            canonical_floors=(),
            canonical_walls=mapped_walls,
        )
    )
    assert (
        floor_finish_boundary_wall_failure(
            mapped_room,
            {wall.canonical_wall_id: wall for wall in mapped_walls},
            quantity_id="parent",
        )
        is None
    )

    l_shape = (
        (0.0, 0.0),
        (12.0, 0.0),
        (12.0, 4.0),
        (6.0, 4.0),
        (6.0, 9.0),
        (0.0, 9.0),
    )
    edge_walls = (
        _parent_wall("lw1", centerline=((0.0, 0.0), (12.0, 0.0))),
        _parent_wall("lw2", centerline=((12.0, 0.0), (12.0, 4.0))),
        _parent_wall("lw3", centerline=((12.0, 4.0), (6.0, 4.0))),
        _parent_wall("lw4", centerline=((6.0, 4.0), (6.0, 9.0))),
        _parent_wall("lw5", centerline=((6.0, 9.0), (0.0, 9.0))),
        _parent_wall("lw6", centerline=((0.0, 9.0), (0.0, 0.0))),
    )
    edge_room = _parent_room(polygon=l_shape)
    edged = cursor_recover_authenticated_parent_bounding_walls(edge_room, edge_walls)
    assert edged["recovered"] is True
    assert edged["canonical_bounding_wall_ids"] == (
        "lw1",
        "lw2",
        "lw3",
        "lw4",
        "lw5",
        "lw6",
    )
    assert edged["skip_unique_bind"] is False
    assert edged["commercial_publishable"] is False


def test_parent_bounding_walls_abstain_on_partial_competing_and_unfinished_faces():
    rectangle = (
        (0.0, 0.0),
        (10.0, 0.0),
        (10.0, 8.0),
        (0.0, 8.0),
    )
    walls = (
        _parent_wall("cw1", members=("raw-a",)),
        _parent_wall("cw2", members=("raw-b",)),
        _parent_wall("cw3", members=("raw-c",)),
        _parent_wall("cw4", members=("raw-d",)),
    )
    partial = cursor_recover_authenticated_parent_bounding_walls(
        _parent_room(
            bounding=("raw-a", "raw-b", "raw-c", "missing"),
            polygon=rectangle,
        ),
        walls,
    )
    assert partial["recovered"] is False
    assert partial["wall_relationships_complete"] is False
    assert partial["canonical_bounding_wall_ids"] == ()
    assert partial["skip_unique_bind"] is False

    competing_walls = (
        _parent_wall("cw1", members=("raw-a",)),
        _parent_wall("cw2", members=("raw-a",)),
        _parent_wall("cw3", members=("raw-c",)),
        _parent_wall("cw4", members=("raw-d",)),
    )
    competing = cursor_recover_authenticated_parent_bounding_walls(
        _parent_room(bounding=("raw-a", "raw-b", "raw-c", "raw-d"), polygon=rectangle),
        competing_walls,
    )
    assert competing["recovered"] is False
    assert competing["skip_unique_bind"] is False

    unfinished = cursor_recover_authenticated_parent_bounding_walls(
        _parent_room(bounding=("cw1",), polygon=rectangle),
        (_parent_wall("cw1", role="external_wall"),),
    )
    assert unfinished["recovered"] is False
    assert unfinished["floor_finish_boundary_wall_failure"] == (
        "floor_finish_bounding_wall_not_finished_face"
    )

    unresolved = cursor_recover_authenticated_parent_bounding_walls(
        _parent_room(bounding=("raw-a",), polygon=rectangle),
        (_parent_wall("cw1", members=("raw-a",)),),
        unresolved_wall_candidate_ids=("raw-a",),
    )
    assert unresolved["recovered"] is False
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
    )
    assert exclusive["skip_unique_bind"] is False
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
    )
    assert section_skip["skip_unique_bind"] is True


def test_parent_bounding_walls_apply_to_claim_and_commercial_exporter(monkeypatch):
    from types import SimpleNamespace

    rectangle = (
        (0.0, 0.0),
        (10.0, 0.0),
        (10.0, 8.0),
        (0.0, 8.0),
    )
    walls = (
        _parent_wall("cw1", members=("raw-a",)),
        _parent_wall("cw2", members=("raw-b",)),
        _parent_wall("cw3", members=("raw-c",)),
        _parent_wall("cw4", members=("raw-d",)),
    )
    room = _parent_room(bounding=("raw-a", "raw-b", "raw-c", "raw-d"), polygon=rectangle)
    floor = SimpleNamespace(
        canonical_floor_id="floor-1",
        room_entity_id="room-1",
        bounding_wall_ids=(),
        canonical_bounding_wall_ids=(),
    )
    claim = SimpleNamespace(
        canonical_rooms=(room,),
        canonical_floors=(floor,),
        canonical_walls=walls,
        unresolved_wall_candidate_ids=(),
        section_source_runtime=object(),
    )
    applied = cursor_apply_authenticated_parent_bounding_walls_to_claim(claim)
    assert room.canonical_bounding_wall_ids == ("cw1", "cw2", "cw3", "cw4")
    assert room.wall_relationships_complete is True
    assert floor.canonical_bounding_wall_ids == ("cw1", "cw2", "cw3", "cw4")
    assert applied is claim

    captured = {}

    def _export(**kwargs):
        captured.update(kwargs)
        parent = kwargs["claim"].canonical_rooms[0]
        assert parent.wall_relationships_complete is True
        assert parent.canonical_bounding_wall_ids == ("cw1", "cw2", "cw3", "cw4")
        return object(), ({"quantity": 8, "quantity_family": "floor_finish_area"},), ()

    monkeypatch.setattr(
        "pb_live_section_customer_output.project_live_section_customer_output",
        _export,
    )
    issued = cursor_issue_authenticated_section_through_commercial_exporter(
        claim,
        workspace_id=1,
        project_id="test",
        families=("floor_finish_area",),
    )
    assert issued["issued"] is True
    assert issued["skip_unique_bind"] is False
    assert issued["measurement_authorized"] is False
    assert issued["commercial_publishable"] is False
    assert issued["unique_floor_mark_bind_allowed"] is False
    assert issued["parent_bounding_walls_recovered"] is True
    assert captured["families"] == ("floor_finish_area",)
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
    )
    assert exclusive["skip_unique_bind"] is False


def _assert_w10_unpublished_gate(
    helper,
    kind,
    receipts_key,
    flag_key,
    extra_false,
):
    receipts = ({"kind": kind},)
    sanitised = helper(receipts)
    assert sanitised["skip_unique_bind"] is False
    assert sanitised["wall_authority"] is False
    assert sanitised["existence_authority"] is False
    assert sanitised["opening_authority"] is False
    assert sanitised["prediction_input"] is False
    assert sanitised["takeoff_eligible"] is False
    assert sanitised["measurement_authorized"] is False
    for key in extra_false:
        assert sanitised[key] is False
    assert len(sanitised[receipts_key]) == 1
    extractor = type("Extractor", (), {})()
    extractor.cursor_raster_recognition_live = {}
    extractor.cursor_raster_canonical_handoff_live = {
        "sidecars": (
            {
                "open_plan_section_evidence": {
                    receipts_key: list(receipts),
                },
            },
        ),
    }
    pkt = cursor_finish_scope_packet_from_extractor(extractor)
    assert len(pkt[receipts_key]) == 1
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
        **{receipts_key: pkt.get(receipts_key)},
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive[flag_key] is True
    assert exclusive["measurement_authorized"] is False
    assert exclusive["unique_floor_mark_bind_allowed"] is False
    assert exclusive["cu30_sidecar_is_not_unique_bind"] is True
    section_skip = cursor_section_not_room_bind_gate(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
        candidate_count=1,
        **{receipts_key: pkt.get(receipts_key)},
    )
    assert section_skip["skip_unique_bind"] is True
    copied = cursor_copy_review_dimension_tokens_onto_section_row(
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "skip_unique_bind": True,
        },
        **{receipts_key: pkt.get(receipts_key)},
    )
    assert copied["skip_unique_bind"] is True
    assert copied["measurement_authorized"] is False
    assert copied["wall_authority"] is False
    assert len(copied[receipts_key]) == 1


def test_w10_does_not_publish_floor_area_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_publish_floor_area,
        "raster_w10_floor_area",
        "raster_w10_floor_area_receipts",
        "w10_does_not_publish_floor_area",
        ("specified_floor_area_published", "floor_area_from_w10"),
    )


def test_w10_wall_height_stays_unmeasured_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_wall_height_stays_unmeasured,
        "raster_w10_wall_height",
        "raster_w10_wall_height_receipts",
        "w10_wall_height_stays_unmeasured",
        ("wall_height_published", "height_from_w10"),
    )


def test_w10_room_height_stays_unmeasured_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_room_height_stays_unmeasured,
        "raster_w10_room_height",
        "raster_w10_room_height_receipts",
        "w10_room_height_stays_unmeasured",
        ("room_height_published", "room_height_from_w10"),
    )


def test_w10_unresolved_endpoints_stay_unmeasured_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_unresolved_endpoints_stay_unmeasured,
        "raster_w10_unresolved_endpoints",
        "raster_w10_unresolved_endpoints_receipts",
        "w10_unresolved_endpoints_stay_unmeasured",
        ("endpoints_published", "endpoints_from_w10"),
    )


def test_w10_never_emits_canonical_opening_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_opening,
        "raster_w10_canonical_opening",
        "raster_w10_canonical_opening_receipts",
        "w10_never_emits_canonical_opening",
        ("canonical_opening_emitted", "opening_from_w10"),
    )


def test_w10_does_not_compose_a_building_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_compose_a_building,
        "raster_w10_building",
        "raster_w10_building_receipts",
        "w10_does_not_compose_a_building",
        ("canonical_building_emitted", "canonical_project_emitted"),
    )


def test_w10_level_elevation_stays_unmeasured_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_level_elevation_stays_unmeasured,
        "raster_w10_level_elevation",
        "raster_w10_level_elevation_receipts",
        "w10_level_elevation_stays_unmeasured",
        ("elevation_published", "elevation_from_w10"),
    )


def test_w10_room_number_stays_unpublished_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_room_number_stays_unpublished,
        "raster_w10_room_number",
        "raster_w10_room_number_receipts",
        "w10_room_number_stays_unpublished",
        ("room_number_published", "room_number_from_w10"),
    )


def test_w10_does_not_emit_quantity_evidence_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_emit_quantity_evidence,
        "raster_w10_quantity_evidence",
        "raster_w10_quantity_evidence_receipts",
        "w10_does_not_emit_quantity_evidence",
        ("quantity_evidence_emitted", "persistence_from_w10"),
    )


def test_w10_level_index_is_not_storey_identity_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_level_index_is_not_storey_identity,
        "raster_w10_level_index",
        "raster_w10_level_index_receipts",
        "w10_level_index_is_not_storey_identity",
        ("level_index_is_storey", "storey_from_w10"),
    )


def test_w10_never_emits_canonical_floor_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_floor,
        "raster_w10_canonical_floor",
        "raster_w10_canonical_floor_receipts",
        "w10_never_emits_canonical_floor",
        ("canonical_floor_emitted", "floor_from_w10"),
    )


def test_w10_never_emits_canonical_ceiling_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_ceiling,
        "raster_w10_canonical_ceiling",
        "raster_w10_canonical_ceiling_receipts",
        "w10_never_emits_canonical_ceiling",
        ("canonical_ceiling_emitted", "ceiling_from_w10"),
    )


def test_w10_never_emits_canonical_roof_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_roof,
        "raster_w10_canonical_roof",
        "raster_w10_canonical_roof_receipts",
        "w10_never_emits_canonical_roof",
        ("canonical_roof_emitted", "roof_from_w10"),
    )


def test_w10_never_emits_finish_surfaces_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_finish_surfaces,
        "raster_w10_finish_surfaces",
        "raster_w10_finish_surfaces_receipts",
        "w10_never_emits_finish_surfaces",
        ("canonical_surface_emitted", "surface_from_w10"),
    )


def test_w10_space_name_is_not_exclusive_room_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_space_name_is_not_exclusive_room,
        "raster_w10_space_name",
        "raster_w10_space_name_receipts",
        "w10_space_name_is_not_exclusive_room",
        ("space_name_is_exclusive_room", "room_from_w10_name"),
    )


def test_w10_never_emits_canonical_soffit_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_soffit,
        "raster_w10_canonical_soffit",
        "raster_w10_canonical_soffit_receipts",
        "w10_never_emits_canonical_soffit",
        ("canonical_soffit_emitted", "soffit_from_w10"),
    )


def test_w10_never_emits_canonical_column_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_column,
        "raster_w10_canonical_column",
        "raster_w10_canonical_column_receipts",
        "w10_never_emits_canonical_column",
        ("canonical_column_emitted", "column_from_w10"),
    )


def test_w10_does_not_wire_live_extraction_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_wire_live_extraction,
        "raster_w10_live_extraction",
        "raster_w10_live_extraction_receipts",
        "w10_does_not_wire_live_extraction",
        ("live_extraction_wired", "publishing_from_w10"),
    )


def test_w10_never_emits_canonical_balcony_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_balcony,
        "raster_w10_canonical_balcony",
        "raster_w10_canonical_balcony_receipts",
        "w10_never_emits_canonical_balcony",
        ("canonical_balcony_emitted", "balcony_from_w10"),
    )


def test_w10_never_emits_canonical_parapet_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_parapet,
        "raster_w10_canonical_parapet",
        "raster_w10_canonical_parapet_receipts",
        "w10_never_emits_canonical_parapet",
        ("canonical_parapet_emitted", "parapet_from_w10"),
    )


def test_w10_does_not_redecide_interior_exterior_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_redecide_interior_exterior,
        "raster_w10_interior_exterior",
        "raster_w10_interior_exterior_receipts",
        "w10_does_not_redecide_interior_exterior",
        ("interior_exterior_redecided", "exterior_from_w10"),
    )


def test_w10_never_emits_canonical_balustrade_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_balustrade,
        "raster_w10_canonical_balustrade",
        "raster_w10_canonical_balustrade_receipts",
        "w10_never_emits_canonical_balustrade",
        ("canonical_balustrade_emitted", "balustrade_from_w10"),
    )


def test_w10_never_emits_canonical_screen_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_never_emits_canonical_screen,
        "raster_w10_canonical_screen",
        "raster_w10_canonical_screen_receipts",
        "w10_never_emits_canonical_screen",
        ("canonical_screen_emitted", "screen_from_w10"),
    )


def test_w10_does_not_resolve_ambiguous_host_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_resolve_ambiguous_host,
        "raster_w10_ambiguous_host",
        "raster_w10_ambiguous_host_receipts",
        "w10_does_not_resolve_ambiguous_host",
        ("host_wall_picked", "ambiguous_host_resolved"),
    )


def test_w10_level_review_stays_required_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_level_review_stays_required,
        "raster_w10_level_review",
        "raster_w10_level_review_receipts",
        "w10_level_review_stays_required",
        ("level_review_confirmed", "review_from_w10"),
    )


def test_w10_opening_host_ids_are_informational_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_opening_host_ids_are_informational,
        "raster_w10_host_ids",
        "raster_w10_host_ids_receipts",
        "w10_opening_host_ids_are_informational",
        ("host_ids_are_authority", "host_from_metadata"),
    )


def test_w10_does_not_redecide_w8_not_unique_bind():
    _assert_w10_unpublished_gate(
        cursor_w10_does_not_redecide_w8,
        "raster_w10_w8",
        "raster_w10_w8_receipts",
        "w10_does_not_redecide_w8",
        ("w8_redecided", "labels_from_w10"),
    )

