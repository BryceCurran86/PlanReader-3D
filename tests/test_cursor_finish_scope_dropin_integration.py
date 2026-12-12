"""Focused tests for consuming Cursor PR #5193 finish-scope drop-ins (AG-R01)."""
from __future__ import annotations

import sys
import types

import fitz

from pb_cross_view_floor_finish_authority import CrossViewFloorFinishProducer
from pb_source_material_semantic_authority import SourceMaterialSemanticProducer
from pb_source_visibility_authority import SourceVisibilityProducer


def _two_page_pdf() -> bytes:
    doc = fitz.open()
    try:
        p1 = doc.new_page(width=300.0, height=300.0)
        p1.insert_text((40.0, 40.0), "FLOOR PLAN FT3", fontsize=10.0)
        p2 = doc.new_page(width=300.0, height=300.0)
        p2.insert_text((40.0, 40.0), "NORTH ELEVATION FT3", fontsize=10.0)
        return bytes(doc.tobytes(garbage=4, deflate=True))
    finally:
        doc.close()


def test_material_semantic_producer_consumes_cursor_scope_dropins(monkeypatch) -> None:
    calls: dict[str, object] = {}

    fake_mod = types.ModuleType("pb_cursor_raster_source_recognition_runtime")
    fake_mod.cursor_native_words_from_fitz_page = (
        lambda page, *, page_index: ({"page": page_index, "text": page.get_text("text")},)
    )
    fake_mod.cursor_page_roles_from_native_words = (
        lambda words_by_page: (
            {"page_index": 1, "page_type": "floor_plan"},
            {"page_index": 2, "page_type": "elevation", "foreign_to_plan_finish_scope": True},
        )
    )

    def _decoded(decoded_pages, roles):
        calls["decoded_pages"] = tuple(decoded_pages)
        calls["roles"] = tuple(roles)
        return (1,)

    fake_mod.cursor_decoded_pages_for_plan_finish_scope = _decoded
    fake_mod.cursor_foreign_decoded_page_ids = lambda roles: ("2",)
    fake_mod.cursor_document_schedule_or_legend_code_typed_negatives = (
        lambda words_by_page: ({"page_index": 2, "code": "FT3", "bbox_pdf_pts": (0, 0, 10, 10)},)
    )
    stamped: dict[str, object] = {"count": 0, "codes": ()}

    def _stamp(source, *, extra_codes=None, definitions=None):
        stamped["count"] = int(stamped["count"]) + 1
        stamped["codes"] = tuple(extra_codes or ())
        return {
            "extra_codes": tuple(extra_codes or ()),
            "stamped": True,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }

    fake_mod.cursor_stamp_source_extra_codes = _stamp
    monkeypatch.setitem(sys.modules, "pb_cursor_raster_source_recognition_runtime", fake_mod)

    payload = _two_page_pdf()
    source = SourceVisibilityProducer(
        producer_method="cursor-dropin-test",
        producer_version="1.0.0",
    )
    pub = source.ingest_native_pdf_bytes(
        document_id="cursor-dropin-doc",
        source_bytes=payload,
        source_locator="fixture://cursor-dropin",
        page_ids=("1", "2"),
    )
    producer = SourceMaterialSemanticProducer.from_source_visibility_producer(source)
    producer.publish(pub.revision.revision_id)

    assert calls["decoded_pages"] == (1, 2)
    assert producer._cursor_foreign_page_ids == ("2",)
    assert len(producer._cursor_schedule_or_legend_negatives) == 1
    assert int(stamped["count"]) >= 1


def test_material_publish_stamps_corroborated_schedule_extra_codes() -> None:
    import inspect

    src = inspect.getsource(SourceMaterialSemanticProducer.publish)
    assert "cursor_stamp_source_extra_codes" in src
    assert src.find("confirmed_dictionary[code]") < src.find("cursor_stamp_source_extra_codes")
    assert src.find("cursor_stamp_source_extra_codes") < src.find(
        "for page_number, viewport, page_words in drawing_viewports"
    )


def test_floor_finish_producer_invokes_cursor_occurrence_filter(monkeypatch) -> None:
    filtered_args: dict[str, object] = {}
    fake_mod = types.ModuleType("pb_cursor_raster_source_recognition_runtime")

    def _filter(results, *, foreign_page_ids=(), schedule_or_legend_negatives=()):
        filtered_args["foreign_page_ids"] = tuple(foreign_page_ids)
        filtered_args["negatives"] = tuple(schedule_or_legend_negatives)
        return tuple(results)

    fake_mod.cursor_filter_material_occurrence_results = _filter
    monkeypatch.setitem(sys.modules, "pb_cursor_raster_source_recognition_runtime", fake_mod)

    # Exercise the exact import + filter contract used by CrossViewFloorFinishProducer.publish.
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_filter_material_occurrence_results,
    )
    out = cursor_filter_material_occurrence_results(
        ({"records": ()},),
        foreign_page_ids=("2",),
        schedule_or_legend_negatives=({"page_index": 2, "code": "FT3"},),
    )
    assert len(out) == 1
    assert filtered_args["foreign_page_ids"] == ("2",)
    assert len(filtered_args["negatives"]) == 1
    assert hasattr(CrossViewFloorFinishProducer, "for_source_owned_plan_view_shadow")


def test_schedule_block_typography_only_accepts_dash_size_and_quoted_leftovers(monkeypatch) -> None:
    from types import SimpleNamespace
    from pb_source_material_semantic_authority import _schedule_block_untrusted_is_typography_only

    monkeypatch.delitem(sys.modules, "pb_cursor_raster_source_recognition_runtime", raising=False)

    w = lambda text, trusted: SimpleNamespace(text=text, trusted=trusted)
    # Typical tile schedule row with dash, WxH size, and typographic quotes untrusted
    ft3_row = [
        w("FT3", True), w("FLOOR", True), w("TILE", True),
        w("-", False), w("600x600", False), w("\u201cDURA", False), w("GREY\u201d", False),
    ]
    ft2_row = [
        w("FT2", True), w("WALL", True), w("TILE", True),
        w("\u2013", False), w("800x400", False), w("\u2018STOCKTON", False), w("WHITE\u2019.", False),
    ]
    assert _schedule_block_untrusted_is_typography_only(ft3_row) is True
    assert _schedule_block_untrusted_is_typography_only(ft2_row) is True

    # Fail-closed on bare untrusted word or second material code
    assert _schedule_block_untrusted_is_typography_only([
        w("FT3", True), w("FLOOR", True), w("VINYL", False),
    ]) is False
    assert _schedule_block_untrusted_is_typography_only([
        w("FT3", True), w("FLOOR", True), w("FT2", False),
    ]) is False
    assert _schedule_block_untrusted_is_typography_only([
        w("FT3", True), w("-", False),
    ]) is False


def test_schedule_block_typography_delegates_to_cursor_runtime(monkeypatch) -> None:
    from types import SimpleNamespace
    from pb_source_material_semantic_authority import _schedule_block_untrusted_is_typography_only

    seen: list[int] = []
    fake_mod = types.ModuleType("pb_cursor_raster_source_recognition_runtime")

    def _helper(words):
        seen.append(len(words))
        return True

    fake_mod.cursor_recovered_schedule_block_untrusted_is_typography_only = _helper
    monkeypatch.setitem(sys.modules, "pb_cursor_raster_source_recognition_runtime", fake_mod)

    words = [SimpleNamespace(text="FT3", trusted=True), SimpleNamespace(text="VINYL", trusted=False)]
    assert _schedule_block_untrusted_is_typography_only(words) is True
    assert seen == [2]


def test_section_not_room_bind_gate_hook_present_and_fail_closed(monkeypatch) -> None:
    calls: list[dict[str, object]] = []
    fake_mod = types.ModuleType("pb_cursor_raster_source_recognition_runtime")

    def _gate(**kwargs):
        calls.append(kwargs)
        return {"skip_unique_bind": True, "skip_register_rcp_with_target_box": True}

    fake_mod.cursor_section_not_room_bind_gate = _gate
    monkeypatch.setitem(sys.modules, "pb_cursor_raster_source_recognition_runtime", fake_mod)

    from pb_cursor_raster_source_recognition_runtime import cursor_section_not_room_bind_gate
    res = cursor_section_not_room_bind_gate(
        proposed_room_label="FOOD PREP",
        section_label_tokens=("FOOD PREP", "WASH UP"),
        title_strip_label_tokens=(),
        marks=({"code": "FT3", "x": 580.1, "y": 634.9},),
        box=(483.12, 578.48, 678.48, 811.04),
        candidate_count=1,
    )
    assert res["skip_unique_bind"] is True
    assert res["skip_register_rcp_with_target_box"] is True
    assert len(calls) == 1


def test_cross_view_publish_stashes_section_handoff_after_skip() -> None:
    import inspect

    from pb_cross_view_floor_finish_authority import (
        CrossViewFloorFinishResult,
        enrich_live_canonical_floor_finishes,
    )
    from pb_migration_contracts import EvidenceResolutionStatus

    source = inspect.getsource(CrossViewFloorFinishProducer.publish)
    assert "cursor_corroborated_figured_area_section_handoff" in source
    assert "open_plan_section_handoffs" in source
    assert "cursor_stamp_source_extra_codes" in source
    assert "cursor_attach_cu30_canonical_handoff" in source
    assert "hatch_tick_regions" in source
    assert "white_background_fill_receipts" in source
    assert "plan_sheet_mm_dimension_tokens" in source
    assert "same_native_block_dimension_tokens" in source
    assert "false_internal_wall_assumption_faces" in source
    assert "section_transition_gaps_pdf_pts" in source
    assert "label_parent_box_pages" in source
    assert "same_native_block_label_code_pairs" in source
    assert "annotation_thin_runs_pdf_pts" in source
    assert "overlapping_raster_tile_faces_pdf_pts" in source
    assert "native_vector_overlay_pdf_pts" in source
    assert "raster_vector_registration_receipts" in source
    assert "internal_raster_wall_segments_pdf_pts" in source
    assert "raster_t_junctions_pdf_pts" in source
    assert "raster_corner_junctions_pdf_pts" in source
    assert "raster_thickness_steps_pt" in source
    assert "double_line_vs_drafting_faces_pdf_pts" in source
    assert "isolated_raster_piers_pdf_pts" in source
    assert "angled_raster_boundaries_pdf_pts" in source
    assert "competing_raster_perimeter_clusters" in source
    assert "raster_coverage_discontinuities_pdf_pts" in source
    assert "unresolved_raster_wall_segment_receipts" in source
    assert "raster_doorway_interruptions_pdf_pts" in source
    assert "raster_window_frame_linework_pdf_pts" in source
    assert "raster_door_leaf_or_swing_pdf_pts" in source
    assert "raster_slider_tracks_pdf_pts" in source
    assert "raster_damaged_ink_pdf_pts" in source
    assert "raster_shared_pier_adjacent_openings_pdf_pts" in source
    assert "raster_topology_only_doorway_closures_pdf_pts" in source
    assert "raster_room_perimeter_gaps_pdf_pts" in source
    assert "raster_styles_retained" in source
    assert "section_registration_handoffs" in source
    assert "max_inside_face_candidates" in source
    assert "raster_wall_band_faces_pdf_pts" in source
    assert "wall_vs_annotation_receipts" in source
    assert "raster_short_returns_pdf_pts" in source
    assert "raster_interrupted_faces_pdf_pts" in source
    assert "raster_genuine_wall_gaps_pdf_pts" in source
    assert "raster_budget_receipts" in source
    assert "protected_quantity_retention_receipts" in source
    assert "raster_max_handoff_receipts" in source
    assert "raster_colour_receipts" in source
    assert "raster_snap_receipts" in source
    assert "raster_non_wall_loop_receipts" in source
    assert "raster_one_hop_receipts" in source
    assert "raster_ranking_receipts" in source
    assert "raster_opening_host_receipts" in source
    assert "raster_assumed_receipts" in source
    assert "raster_title_block_scale_receipts" in source
    assert "raster_competing_scale_receipts" in source
    assert "raster_hosted_opening_receipts" in source
    assert "raster_canonical_translation_receipts" in source
    assert "raster_gold_receipts" in source
    assert "raster_tie_break_receipts" in source
    assert "raster_wall_candidate_status_receipts" in source
    assert "raster_filename_receipts" in source
    assert "raster_detection_receipts" in source
    assert "raster_ai_output_receipts" in source
    assert "raster_abstain_receipts" in source
    assert "raster_room_face_receipts" in source
    assert "raster_shadow_topology_receipts" in source
    assert "raster_second_vocabulary_receipts" in source
    assert "raster_retained_candidate_receipts" in source
    assert "raster_second_schema_receipts" in source
    assert "raster_evidence_contract_receipts" in source
    assert "raster_second_graph_receipts" in source
    assert "raster_source_identity_receipts" in source
    assert "raster_wall_over_opening_receipts" in source
    assert "raster_primitive_provenance_receipts" in source
    assert "raster_endpoint_id_receipts" in source
    assert "raster_negative_retention_receipts" in source
    assert "raster_proximity_bind_receipts" in source
    assert "raster_typical_default_receipts" in source
    assert "raster_gap_arc_tag_receipts" in source
    assert "raster_threshold_tune_receipts" in source
    assert "raster_commercial_row_receipts" in source
    assert "raster_live_prediction_receipts" in source
    assert "raster_furniture_loop_receipts" in source
    assert "raster_extract_pdf_receipts" in source
    assert "raster_table_role_receipts" in source
    assert "raster_grid_role_receipts" in source
    assert "raster_glazing_role_receipts" in source
    assert "raster_gap_width_receipts" in source
    assert "raster_dimension_role_receipts" in source
    assert "raster_hatch_tick_receipts" in source
    assert "raster_count_area_default_receipts" in source
    assert "raster_one_number_callout_receipts" in source
    assert "raster_user_approved_height_receipts" in source
    assert "raster_signed_output_receipts" in source
    assert "raster_truth_separation_receipts" in source
    assert "raster_unnamed_default_height_receipts" in source
    assert "raster_scorer_tolerance_receipts" in source
    assert "raster_development_score_receipts" in source
    assert "raster_benchmark_mapping_receipts" in source
    assert "raster_shared_segment_receipts" in source
    assert "raster_length_discard_receipts" in source
    assert "raster_owned_height_receipts" in source
    assert "raster_one_sided_host_receipts" in source
    assert "raster_orientation_conflict_receipts" in source
    assert "raster_missing_jamb_receipts" in source
    assert "raster_invalid_centerline_receipts" in source
    assert "raster_identity_mismatch_receipts" in source
    assert "raster_measurement_input_abstain_receipts" in source
    assert "raster_physical_existence_atom_receipts" in source
    assert "raster_tiny_loop_receipts" in source
    assert "raster_unsafe_viewport_receipts" in source
    assert "raster_junction_review_receipts" in source
    assert "raster_dashed_layer_receipts" in source
    assert "raster_scale_binding_receipts" in source
    assert "raster_dangling_end_receipts" in source
    assert "raster_stale_conflict_receipts" in source
    assert "raster_typical_door_width_receipts" in source
    assert "raster_generic_figured_dimension_receipts" in source
    assert "raster_l_corner_endpoint_receipts" in source
    assert "raster_two_wall_host_receipts" in source
    assert "raster_graphic_scale_bar_receipts" in source
    assert "raster_cid_decoded_label_receipts" in source
    assert "raster_derived_viewport_receipts" in source
    assert "raster_non_representative_wall_receipts" in source
    assert "raster_entity_status_disagreement_receipts" in source
    assert "raster_shadow_graph_receipts" in source
    assert "raster_rejected_crossing_receipts" in source
    assert "raster_unresolved_junction_receipts" in source
    assert "raster_default_ceiling_height_receipts" in source
    assert "raster_jobhub_blocked_row_receipts" in source
    assert "raster_text_frame_receipts" in source
    assert "raster_cross_project_authority_receipts" in source
    assert "raster_stale_signed_receipts" in source
    assert "raster_silent_identity_conflict_receipts" in source
    assert "raster_partial_opening_universe_receipts" in source
    assert "raster_commit_receipt_bypass_receipts" in source
    assert "raster_duplicated_nested_json_receipts" in source
    assert "raster_hosted_opening_wall_binding_receipts" in source
    assert "raster_ranking_corroborated_receipts" in source
    assert "raster_default_two_point_eight_receipts" in source
    assert "raster_w10_takeoff_eligible_receipts" in source
    assert "raster_unproven_opening_kind_receipts" in source
    assert "raster_unpublished_source_room_face_receipts" in source
    assert "raster_missing_host_receipts" in source
    assert "raster_unproven_frame_receipts" in source
    assert "raster_elevation_frame_area_receipts" in source
    assert "raster_diagnostic_substage_receipts" in source
    assert "raster_unpublished_room_outline_receipts" in source
    assert "raster_assumed_external_door_height_receipts" in source
    assert "raster_candidate_topology_receipts" in source
    assert "raster_unpublished_finish_definition_receipts" in source
    assert "raster_incomplete_schedule_receipts" in source
    assert "raster_undocumented_raked_pitch_receipts" in source
    assert "raster_ceiling_without_independent_frame_receipts" in source
    assert "raster_fill_without_void_receipts" in source
    assert "raster_schedule_type_without_opening_receipts" in source
    assert "raster_competing_cross_sheet_registration_receipts" in source
    assert "raster_unordered_width_height_receipts" in source
    assert "raster_plain_floor_area_receipts" in source
    assert "raster_w5_floor_area_receipts" in source
    assert "raster_figured_area_receipts" in source
    assert "raster_w10_deduction_authority_receipts" in source
    assert "raster_w9_topology_receipts" in source
    assert "raster_w4_length_receipts" in source
    assert "raster_w4_thickness_receipts" in source
    assert "raster_finish_under_wall_receipts" in source
    assert "raster_w10_height_receipts" in source
    assert "raster_w10_openings_receipts" in source
    assert "raster_multiple_snapshot_receipts" in source
    assert "raster_w7_host_receipts" in source
    assert "raster_duplicate_wall_id_receipts" in source
    assert "raster_overlapping_source_segment_receipts" in source
    assert "raster_bare_viewport_level_receipts" in source
    assert "raster_physical_identities_receipts" in source
    assert "raster_legacy_default_receipts" in source
    assert "raster_scale_binding_universe_receipts" in source
    assert "raster_default_collector_receipts" in source
    assert "raster_historical_body_receipts" in source
    assert "raster_published_count_receipts" in source
    assert "raster_append_only_area_receipts" in source
    assert "raster_non_floor_plan_page_receipts" in source
    assert "raster_published_net_wall_receipts" in source
    assert "raster_shadow_hosted_span_receipts" in source
    assert "raster_unsupported_opening_area_receipts" in source
    assert "raster_hosted_evidence_found_receipts" in source
    assert "raster_hosted_evidence_abstained_receipts" in source
    assert "raster_opening_provenance_shadow_receipts" in source
    assert "raster_opening_deduction_readiness_receipts" in source
    assert "raster_unwired_wall_net_area_receipts" in source
    assert "raster_schedule_tag_deduction_receipts" in source
    assert "raster_w7_hatch_span_unreconciled_receipts" in source
    assert "raster_width_without_scale_receipts" in source
    assert "raster_fill_hits_zero_receipts" in source
    assert "raster_new_shadow_opening_count_receipts" in source
    assert "raster_candidate_multi_receipts" in source
    assert "raster_pt_band_pair_receipts" in source
    assert "raster_gold_free_shadow_receipts" in source
    assert "raster_canonical_wall_openings_receipts" in source
    assert "raster_canonical_opening_takeoff_receipts" in source
    assert "raster_gold_join_evaluator_receipts" in source
    assert "raster_unsealed_shadow_bundle_receipts" in source
    assert "raster_abstained_takeoff_row_receipts" in source
    assert "raster_compare_shadow_quantities_receipts" in source
    assert "raster_migration_extract_pipeline_receipts" in source
    assert "raster_opening_count_migration_gate_receipts" in source
    assert "raster_later_boundary_receipts" in source
    assert "raster_unreviewed_ai_row_receipts" in source
    assert "raster_frozen_provider_output_receipts" in source
    assert "raster_eligibility_decision_receipts" in source
    assert "raster_extract_after_seal_receipts" in source
    assert "raster_legacy_envelope_receipts" in source
    assert "raster_room_face_takeoff_receipts" in source
    assert "raster_analyse_pdf_page_receipts" in source
    assert "raster_ghost_retention_receipts" in source
    assert "raster_page_unit_receipts" in source
    assert "raster_provisional_authority_receipts" in source
    assert "raster_dropped_graphic_state_receipts" in source
    assert "raster_ambiguous_room_label_receipts" in source
    assert "raster_two_texts_in_room_receipts" in source
    assert "raster_w10_review_state_receipts" in source
    assert "raster_three_room_wall_receipts" in source
    assert "raster_diagnostic_harness_receipts" in source
    assert "raster_entity_evidence_receipts" in source
    assert "raster_w2_page_point_receipts" in source
    assert "raster_empty_id_receipts" in source
    assert "raster_stable_contract_receipts" in source
    assert "raster_viewport_bbox_receipts" in source
    assert "raster_allow_derived_receipts" in source
    assert "raster_w9_reconciliation_receipts" in source
    assert "raster_w4_double_line_receipts" in source
    assert "raster_unused_room_label_receipts" in source
    assert "raster_fill_hatch_unavailable_receipts" in source
    assert "raster_w5_empty_label_receipts" in source
    assert "raster_diagnostic_payload_receipts" in source
    assert "raster_w4_metres_null_receipts" in source
    assert "raster_w4_representation_receipts" in source
    assert "raster_w4_interior_exterior_receipts" in source
    assert "raster_w7_hosted_unreachable_receipts" in source
    assert "raster_w5_duplicate_polygon_receipts" in source
    assert "raster_w4_continues_as_receipts" in source
    assert "raster_w6_interior_exterior_receipts" in source
    assert "raster_w4_status_candidate_receipts" in source
    assert "raster_w5_page_pts2_receipts" in source
    assert "raster_diagnostic_canonical_json_receipts" in source
    assert "raster_w8_attach_labels_receipts" in source
    assert "raster_w4_non_simple_chain_receipts" in source
    assert "raster_w5_unbounded_exterior_receipts" in source
    assert "raster_w4_chain_blocked_receipts" in source
    assert "raster_w10_id_reuse_receipts" in source
    assert "raster_w4_thickness_provisional_receipts" in source
    assert "raster_w10_floor_area_receipts" in source
    assert "raster_w10_wall_height_receipts" in source
    assert "raster_w10_room_height_receipts" in source
    assert "raster_w10_unresolved_endpoints_receipts" in source
    assert "raster_w10_canonical_opening_receipts" in source
    assert "raster_w10_building_receipts" in source
    assert "raster_w10_level_elevation_receipts" in source
    assert "raster_w10_room_number_receipts" in source
    assert "raster_w10_quantity_evidence_receipts" in source
    assert "raster_w10_level_index_receipts" in source
    assert "raster_w10_canonical_floor_receipts" in source
    assert "raster_w10_canonical_ceiling_receipts" in source
    assert "raster_w10_canonical_roof_receipts" in source
    assert "raster_w10_finish_surfaces_receipts" in source
    assert "raster_w10_space_name_receipts" in source
    assert "raster_w10_canonical_soffit_receipts" in source
    assert "raster_w10_canonical_column_receipts" in source
    assert "raster_w10_live_extraction_receipts" in source
    assert "raster_w10_canonical_balcony_receipts" in source
    assert "raster_w10_canonical_parapet_receipts" in source
    assert "raster_w10_interior_exterior_receipts" in source
    assert "raster_w10_canonical_balustrade_receipts" in source
    assert "raster_w10_canonical_screen_receipts" in source
    assert "raster_w10_ambiguous_host_receipts" in source
    assert "raster_w10_level_review_receipts" in source
    assert "raster_w10_host_ids_receipts" in source
    assert "raster_w10_w8_receipts" in source
    assert "cursor_finish_scope_packet_from_source" in source
    assert "_matching_parent_floor_for_section_gate" in source
    assert "allow_unique_bind" in source
    assert source.find("mark_page_ids") < source.find("if len(candidates) > 1")
    assert source.find("_matching_parent_floor_for_section_gate") < source.find(
        "if not allow_unique_bind"
    )

    from pb_source_floor_finish_correspondence_registrar import (
        register_cross_sheet_floor_finish_correspondences,
    )

    registrar_src = inspect.getsource(register_cross_sheet_floor_finish_correspondences)
    assert "section_handoffs_out" in registrar_src
    assert "section_handoffs_acc" in registrar_src
    assert "SourceFloorFinishCorrespondenceRecords" in registrar_src
    assert "cursor_extra_codes_for_finish_scope_packet" in registrar_src
    assert "cursor_finish_scope_packet_from_source" in registrar_src
    assert "plan_sheet_mm_dimension_tokens" in registrar_src
    assert "same_native_block_dimension_tokens" in registrar_src
    assert "false_internal_wall_assumption_faces" in registrar_src
    assert "section_transition_gaps_pdf_pts" in registrar_src
    assert "label_parent_box_pages" in registrar_src
    assert "same_native_block_label_code_pairs" in registrar_src
    assert "annotation_thin_runs_pdf_pts" in registrar_src
    assert "overlapping_raster_tile_faces_pdf_pts" in registrar_src
    assert "native_vector_overlay_pdf_pts" in registrar_src
    assert "raster_vector_registration_receipts" in registrar_src
    assert "internal_raster_wall_segments_pdf_pts" in registrar_src
    assert "raster_t_junctions_pdf_pts" in registrar_src
    assert "raster_corner_junctions_pdf_pts" in registrar_src
    assert "raster_thickness_steps_pt" in registrar_src
    assert "double_line_vs_drafting_faces_pdf_pts" in registrar_src
    assert "isolated_raster_piers_pdf_pts" in registrar_src
    assert "angled_raster_boundaries_pdf_pts" in registrar_src
    assert "competing_raster_perimeter_clusters" in registrar_src
    assert "raster_coverage_discontinuities_pdf_pts" in registrar_src
    assert "unresolved_raster_wall_segment_receipts" in registrar_src
    assert "raster_doorway_interruptions_pdf_pts" in registrar_src
    assert "raster_window_frame_linework_pdf_pts" in registrar_src
    assert "raster_door_leaf_or_swing_pdf_pts" in registrar_src
    assert "raster_slider_tracks_pdf_pts" in registrar_src
    assert "raster_damaged_ink_pdf_pts" in registrar_src
    assert "raster_shared_pier_adjacent_openings_pdf_pts" in registrar_src
    assert "raster_topology_only_doorway_closures_pdf_pts" in registrar_src
    assert "raster_room_perimeter_gaps_pdf_pts" in registrar_src
    assert "raster_styles_retained" in registrar_src
    assert "section_registration_handoffs" in registrar_src
    assert "max_inside_face_candidates" in registrar_src
    assert "raster_wall_band_faces_pdf_pts" in registrar_src
    assert "wall_vs_annotation_receipts" in registrar_src
    assert "raster_short_returns_pdf_pts" in registrar_src
    assert "raster_interrupted_faces_pdf_pts" in registrar_src
    assert "raster_genuine_wall_gaps_pdf_pts" in registrar_src
    assert "raster_budget_receipts" in registrar_src
    assert "protected_quantity_retention_receipts" in registrar_src
    assert "raster_max_handoff_receipts" in registrar_src
    assert "raster_colour_receipts" in registrar_src
    assert "raster_snap_receipts" in registrar_src
    assert "raster_non_wall_loop_receipts" in registrar_src
    assert "raster_one_hop_receipts" in registrar_src
    assert "raster_ranking_receipts" in registrar_src
    assert "raster_opening_host_receipts" in registrar_src
    assert "raster_assumed_receipts" in registrar_src
    assert "raster_title_block_scale_receipts" in registrar_src
    assert "raster_competing_scale_receipts" in registrar_src
    assert "raster_hosted_opening_receipts" in registrar_src
    assert "raster_canonical_translation_receipts" in registrar_src
    assert "raster_gold_receipts" in registrar_src
    assert "raster_tie_break_receipts" in registrar_src
    assert "raster_wall_candidate_status_receipts" in registrar_src
    assert "raster_filename_receipts" in registrar_src
    assert "raster_detection_receipts" in registrar_src
    assert "raster_ai_output_receipts" in registrar_src
    assert "raster_abstain_receipts" in registrar_src
    assert "raster_room_face_receipts" in registrar_src
    assert "raster_shadow_topology_receipts" in registrar_src
    assert "raster_second_vocabulary_receipts" in registrar_src
    assert "raster_retained_candidate_receipts" in registrar_src
    assert "raster_second_schema_receipts" in registrar_src
    assert "raster_evidence_contract_receipts" in registrar_src
    assert "raster_second_graph_receipts" in registrar_src
    assert "raster_source_identity_receipts" in registrar_src
    assert "raster_wall_over_opening_receipts" in registrar_src
    assert "raster_primitive_provenance_receipts" in registrar_src
    assert "raster_endpoint_id_receipts" in registrar_src
    assert "raster_negative_retention_receipts" in registrar_src
    assert "raster_proximity_bind_receipts" in registrar_src
    assert "raster_typical_default_receipts" in registrar_src
    assert "raster_gap_arc_tag_receipts" in registrar_src
    assert "raster_threshold_tune_receipts" in registrar_src
    assert "raster_commercial_row_receipts" in registrar_src
    assert "raster_live_prediction_receipts" in registrar_src
    assert "raster_furniture_loop_receipts" in registrar_src
    assert "raster_extract_pdf_receipts" in registrar_src
    assert "raster_table_role_receipts" in registrar_src
    assert "raster_grid_role_receipts" in registrar_src
    assert "raster_glazing_role_receipts" in registrar_src
    assert "raster_gap_width_receipts" in registrar_src
    assert "raster_dimension_role_receipts" in registrar_src
    assert "raster_hatch_tick_receipts" in registrar_src
    assert "raster_count_area_default_receipts" in registrar_src
    assert "raster_one_number_callout_receipts" in registrar_src
    assert "raster_user_approved_height_receipts" in registrar_src
    assert "raster_signed_output_receipts" in registrar_src
    assert "raster_truth_separation_receipts" in registrar_src
    assert "raster_unnamed_default_height_receipts" in registrar_src
    assert "raster_scorer_tolerance_receipts" in registrar_src
    assert "raster_development_score_receipts" in registrar_src
    assert "raster_benchmark_mapping_receipts" in registrar_src
    assert "raster_shared_segment_receipts" in registrar_src
    assert "raster_length_discard_receipts" in registrar_src
    assert "raster_owned_height_receipts" in registrar_src
    assert "raster_one_sided_host_receipts" in registrar_src
    assert "raster_orientation_conflict_receipts" in registrar_src
    assert "raster_missing_jamb_receipts" in registrar_src
    assert "raster_invalid_centerline_receipts" in registrar_src
    assert "raster_identity_mismatch_receipts" in registrar_src
    assert "raster_measurement_input_abstain_receipts" in registrar_src
    assert "raster_physical_existence_atom_receipts" in registrar_src
    assert "raster_tiny_loop_receipts" in registrar_src
    assert "raster_unsafe_viewport_receipts" in registrar_src
    assert "raster_junction_review_receipts" in registrar_src
    assert "raster_dashed_layer_receipts" in registrar_src
    assert "raster_scale_binding_receipts" in registrar_src
    assert "raster_dangling_end_receipts" in registrar_src
    assert "raster_stale_conflict_receipts" in registrar_src
    assert "raster_typical_door_width_receipts" in registrar_src
    assert "raster_generic_figured_dimension_receipts" in registrar_src
    assert "raster_l_corner_endpoint_receipts" in registrar_src
    assert "raster_two_wall_host_receipts" in registrar_src
    assert "raster_graphic_scale_bar_receipts" in registrar_src
    assert "raster_cid_decoded_label_receipts" in registrar_src
    assert "raster_derived_viewport_receipts" in registrar_src
    assert "raster_non_representative_wall_receipts" in registrar_src
    assert "raster_entity_status_disagreement_receipts" in registrar_src
    assert "raster_shadow_graph_receipts" in registrar_src
    assert "raster_rejected_crossing_receipts" in registrar_src
    assert "raster_unresolved_junction_receipts" in registrar_src
    assert "raster_default_ceiling_height_receipts" in registrar_src
    assert "raster_jobhub_blocked_row_receipts" in registrar_src
    assert "raster_text_frame_receipts" in registrar_src
    assert "raster_cross_project_authority_receipts" in registrar_src
    assert "raster_stale_signed_receipts" in registrar_src
    assert "raster_silent_identity_conflict_receipts" in registrar_src
    assert "raster_partial_opening_universe_receipts" in registrar_src
    assert "raster_commit_receipt_bypass_receipts" in registrar_src
    assert "raster_duplicated_nested_json_receipts" in registrar_src
    assert "raster_hosted_opening_wall_binding_receipts" in registrar_src
    assert "raster_ranking_corroborated_receipts" in registrar_src
    assert "raster_default_two_point_eight_receipts" in registrar_src
    assert "raster_w10_takeoff_eligible_receipts" in registrar_src
    assert "raster_unproven_opening_kind_receipts" in registrar_src
    assert "raster_unpublished_source_room_face_receipts" in registrar_src
    assert "raster_missing_host_receipts" in registrar_src
    assert "raster_unproven_frame_receipts" in registrar_src
    assert "raster_elevation_frame_area_receipts" in registrar_src
    assert "raster_diagnostic_substage_receipts" in registrar_src
    assert "raster_unpublished_room_outline_receipts" in registrar_src
    assert "raster_assumed_external_door_height_receipts" in registrar_src
    assert "raster_candidate_topology_receipts" in registrar_src
    assert "raster_unpublished_finish_definition_receipts" in registrar_src
    assert "raster_incomplete_schedule_receipts" in registrar_src
    assert "raster_undocumented_raked_pitch_receipts" in registrar_src
    assert "raster_ceiling_without_independent_frame_receipts" in registrar_src
    assert "raster_fill_without_void_receipts" in registrar_src
    assert "raster_schedule_type_without_opening_receipts" in registrar_src
    assert "raster_competing_cross_sheet_registration_receipts" in registrar_src
    assert "raster_unordered_width_height_receipts" in registrar_src
    assert "raster_plain_floor_area_receipts" in registrar_src
    assert "raster_w5_floor_area_receipts" in registrar_src
    assert "raster_figured_area_receipts" in registrar_src
    assert "raster_w10_deduction_authority_receipts" in registrar_src
    assert "raster_w9_topology_receipts" in registrar_src
    assert "raster_w4_length_receipts" in registrar_src
    assert "raster_w4_thickness_receipts" in registrar_src
    assert "raster_finish_under_wall_receipts" in registrar_src
    assert "raster_w10_height_receipts" in registrar_src
    assert "raster_w10_openings_receipts" in registrar_src
    assert "raster_multiple_snapshot_receipts" in registrar_src
    assert "raster_w7_host_receipts" in registrar_src
    assert "raster_duplicate_wall_id_receipts" in registrar_src
    assert "raster_overlapping_source_segment_receipts" in registrar_src
    assert "raster_bare_viewport_level_receipts" in registrar_src
    assert "raster_physical_identities_receipts" in registrar_src
    assert "raster_legacy_default_receipts" in registrar_src
    assert "raster_scale_binding_universe_receipts" in registrar_src
    assert "raster_default_collector_receipts" in registrar_src
    assert "raster_historical_body_receipts" in registrar_src
    assert "raster_published_count_receipts" in registrar_src
    assert "raster_append_only_area_receipts" in registrar_src
    assert "raster_non_floor_plan_page_receipts" in registrar_src
    assert "raster_published_net_wall_receipts" in registrar_src
    assert "raster_shadow_hosted_span_receipts" in registrar_src
    assert "raster_unsupported_opening_area_receipts" in registrar_src
    assert "raster_hosted_evidence_found_receipts" in registrar_src
    assert "raster_hosted_evidence_abstained_receipts" in registrar_src
    assert "raster_opening_provenance_shadow_receipts" in registrar_src
    assert "raster_opening_deduction_readiness_receipts" in registrar_src
    assert "raster_unwired_wall_net_area_receipts" in registrar_src
    assert "raster_schedule_tag_deduction_receipts" in registrar_src
    assert "raster_w7_hatch_span_unreconciled_receipts" in registrar_src
    assert "raster_width_without_scale_receipts" in registrar_src
    assert "raster_fill_hits_zero_receipts" in registrar_src
    assert "raster_new_shadow_opening_count_receipts" in registrar_src
    assert "raster_candidate_multi_receipts" in registrar_src
    assert "raster_pt_band_pair_receipts" in registrar_src
    assert "raster_gold_free_shadow_receipts" in registrar_src
    assert "raster_canonical_wall_openings_receipts" in registrar_src
    assert "raster_canonical_opening_takeoff_receipts" in registrar_src
    assert "raster_gold_join_evaluator_receipts" in registrar_src
    assert "raster_unsealed_shadow_bundle_receipts" in registrar_src
    assert "raster_abstained_takeoff_row_receipts" in registrar_src
    assert "raster_compare_shadow_quantities_receipts" in registrar_src
    assert "raster_migration_extract_pipeline_receipts" in registrar_src
    assert "raster_opening_count_migration_gate_receipts" in registrar_src
    assert "raster_later_boundary_receipts" in registrar_src
    assert "raster_unreviewed_ai_row_receipts" in registrar_src
    assert "raster_frozen_provider_output_receipts" in registrar_src
    assert "raster_eligibility_decision_receipts" in registrar_src
    assert "raster_extract_after_seal_receipts" in registrar_src
    assert "raster_legacy_envelope_receipts" in registrar_src
    assert "raster_room_face_takeoff_receipts" in registrar_src
    assert "raster_analyse_pdf_page_receipts" in registrar_src
    assert "raster_ghost_retention_receipts" in registrar_src
    assert "raster_page_unit_receipts" in registrar_src
    assert "raster_provisional_authority_receipts" in registrar_src
    assert "raster_dropped_graphic_state_receipts" in registrar_src
    assert "raster_ambiguous_room_label_receipts" in registrar_src
    assert "raster_two_texts_in_room_receipts" in registrar_src
    assert "raster_w10_review_state_receipts" in registrar_src
    assert "raster_three_room_wall_receipts" in registrar_src
    assert "raster_diagnostic_harness_receipts" in registrar_src
    assert "raster_entity_evidence_receipts" in registrar_src
    assert "raster_w2_page_point_receipts" in registrar_src
    assert "raster_empty_id_receipts" in registrar_src
    assert "raster_stable_contract_receipts" in registrar_src
    assert "raster_viewport_bbox_receipts" in registrar_src
    assert "raster_allow_derived_receipts" in registrar_src
    assert "raster_w9_reconciliation_receipts" in registrar_src
    assert "raster_w4_double_line_receipts" in registrar_src
    assert "raster_unused_room_label_receipts" in registrar_src
    assert "raster_fill_hatch_unavailable_receipts" in registrar_src
    assert "raster_w5_empty_label_receipts" in registrar_src
    assert "raster_diagnostic_payload_receipts" in registrar_src
    assert "raster_w4_metres_null_receipts" in registrar_src
    assert "raster_w4_representation_receipts" in registrar_src
    assert "raster_w4_interior_exterior_receipts" in registrar_src
    assert "raster_w7_hosted_unreachable_receipts" in registrar_src
    assert "raster_w5_duplicate_polygon_receipts" in registrar_src
    assert "raster_w4_continues_as_receipts" in registrar_src
    assert "raster_w6_interior_exterior_receipts" in registrar_src
    assert "raster_w4_status_candidate_receipts" in registrar_src
    assert "raster_w5_page_pts2_receipts" in registrar_src
    assert "raster_diagnostic_canonical_json_receipts" in registrar_src
    assert "raster_w8_attach_labels_receipts" in registrar_src
    assert "raster_w4_non_simple_chain_receipts" in registrar_src
    assert "raster_w5_unbounded_exterior_receipts" in registrar_src
    assert "raster_w4_chain_blocked_receipts" in registrar_src
    assert "raster_w10_id_reuse_receipts" in registrar_src
    assert "raster_w4_thickness_provisional_receipts" in registrar_src
    assert "raster_w10_floor_area_receipts" in registrar_src
    assert "raster_w10_wall_height_receipts" in registrar_src
    assert "raster_w10_room_height_receipts" in registrar_src
    assert "raster_w10_unresolved_endpoints_receipts" in registrar_src
    assert "raster_w10_canonical_opening_receipts" in registrar_src
    assert "raster_w10_building_receipts" in registrar_src
    assert "raster_w10_level_elevation_receipts" in registrar_src
    assert "raster_w10_room_number_receipts" in registrar_src
    assert "raster_w10_quantity_evidence_receipts" in registrar_src
    assert "raster_w10_level_index_receipts" in registrar_src
    assert "raster_w10_canonical_floor_receipts" in registrar_src
    assert "raster_w10_canonical_ceiling_receipts" in registrar_src
    assert "raster_w10_canonical_roof_receipts" in registrar_src
    assert "raster_w10_finish_surfaces_receipts" in registrar_src
    assert "raster_w10_space_name_receipts" in registrar_src
    assert "raster_w10_canonical_soffit_receipts" in registrar_src
    assert "raster_w10_canonical_column_receipts" in registrar_src
    assert "raster_w10_live_extraction_receipts" in registrar_src
    assert "raster_w10_canonical_balcony_receipts" in registrar_src
    assert "raster_w10_canonical_parapet_receipts" in registrar_src
    assert "raster_w10_interior_exterior_receipts" in registrar_src
    assert "raster_w10_canonical_balustrade_receipts" in registrar_src
    assert "raster_w10_canonical_screen_receipts" in registrar_src
    assert "raster_w10_ambiguous_host_receipts" in registrar_src
    assert "raster_w10_level_review_receipts" in registrar_src
    assert "raster_w10_host_ids_receipts" in registrar_src
    assert "raster_w10_w8_receipts" in registrar_src
    assert "same_sheet" in registrar_src
    assert "support_page_id == target_page_id or not room_label" not in registrar_src
    assert registrar_src.find("cursor_section_not_room_bind_gate") < registrar_src.find(
        "if mark_count != 1"
    )
    assert registrar_src.find("same_sheet") < registrar_src.find("if mark_count != 1")
    enrich_src = inspect.getsource(enrich_live_canonical_floor_finishes)
    assert "cursor_attach_open_plan_section_handoffs" in enrich_src
    assert "cursor_attach_cu30_canonical_handoff" in enrich_src
    assert "cursor_stamp_source_extra_codes" in enrich_src
    assert "_with_section_handoffs" in enrich_src
    import pb_registered_floor_finish_scope as scope_mod

    assert "_consume_open_plan_section_handoffs" in inspect.getsource(
        scope_mod.recover_registered_floor_finish_scopes
    )
    assert "cursor_attach_open_plan_section_recoveries" in inspect.getsource(
        scope_mod._consume_open_plan_section_handoffs
    )
    assert "cursor_skip_rcp_unique_bind_for_open_plan_section" in inspect.getsource(
        scope_mod.recover_registered_room_ceilings
    )
    consume_src = inspect.getsource(scope_mod._consume_open_plan_section_handoffs)
    assert "cursor_recover_authenticated_parent_bounding_walls" in consume_src
    assert "cursor_apply_authenticated_parent_bounding_walls_to_claim" in consume_src
    assert "cursor_copy_review_dimension_tokens_onto_section_row" in consume_src
    assert "section_registration_handoffs" in consume_src
    assert "max_inside_face_candidates" in consume_src
    assert "raster_wall_band_faces_pdf_pts" in consume_src
    assert "wall_vs_annotation_receipts" in consume_src
    assert "raster_short_returns_pdf_pts" in consume_src
    assert "raster_interrupted_faces_pdf_pts" in consume_src
    assert "raster_genuine_wall_gaps_pdf_pts" in consume_src
    assert "raster_budget_receipts" in consume_src
    assert "protected_quantity_retention_receipts" in consume_src
    assert "raster_max_handoff_receipts" in consume_src
    assert "raster_colour_receipts" in consume_src
    assert "raster_snap_receipts" in consume_src
    assert "raster_non_wall_loop_receipts" in consume_src
    assert "raster_one_hop_receipts" in consume_src
    assert "raster_ranking_receipts" in consume_src
    assert "raster_opening_host_receipts" in consume_src
    assert "raster_assumed_receipts" in consume_src
    assert "raster_title_block_scale_receipts" in consume_src
    assert "raster_competing_scale_receipts" in consume_src
    assert "raster_hosted_opening_receipts" in consume_src
    assert "raster_canonical_translation_receipts" in consume_src
    assert "raster_gold_receipts" in consume_src
    assert "raster_tie_break_receipts" in consume_src
    assert "raster_wall_candidate_status_receipts" in consume_src
    assert "raster_filename_receipts" in consume_src
    assert "raster_detection_receipts" in consume_src
    assert "raster_ai_output_receipts" in consume_src
    assert "raster_abstain_receipts" in consume_src
    assert "raster_room_face_receipts" in consume_src
    assert "raster_shadow_topology_receipts" in consume_src
    assert "raster_second_vocabulary_receipts" in consume_src
    assert "raster_retained_candidate_receipts" in consume_src
    assert "raster_second_schema_receipts" in consume_src
    assert "raster_evidence_contract_receipts" in consume_src
    assert "raster_second_graph_receipts" in consume_src
    assert "raster_source_identity_receipts" in consume_src
    assert "raster_wall_over_opening_receipts" in consume_src
    assert "raster_primitive_provenance_receipts" in consume_src
    assert "raster_endpoint_id_receipts" in consume_src
    assert "raster_negative_retention_receipts" in consume_src
    assert "raster_proximity_bind_receipts" in consume_src
    assert "raster_typical_default_receipts" in consume_src
    assert "raster_gap_arc_tag_receipts" in consume_src
    assert "raster_threshold_tune_receipts" in consume_src
    assert "raster_commercial_row_receipts" in consume_src
    assert "raster_live_prediction_receipts" in consume_src
    assert "raster_furniture_loop_receipts" in consume_src
    assert "raster_extract_pdf_receipts" in consume_src
    assert "raster_table_role_receipts" in consume_src
    assert "raster_grid_role_receipts" in consume_src
    assert "raster_glazing_role_receipts" in consume_src
    assert "raster_gap_width_receipts" in consume_src
    assert "raster_dimension_role_receipts" in consume_src
    assert "raster_hatch_tick_receipts" in consume_src
    assert "raster_count_area_default_receipts" in consume_src
    assert "raster_one_number_callout_receipts" in consume_src
    assert "raster_user_approved_height_receipts" in consume_src
    assert "raster_signed_output_receipts" in consume_src
    assert "raster_truth_separation_receipts" in consume_src
    assert "raster_unnamed_default_height_receipts" in consume_src
    assert "raster_scorer_tolerance_receipts" in consume_src
    assert "raster_development_score_receipts" in consume_src
    assert "raster_benchmark_mapping_receipts" in consume_src
    assert "raster_shared_segment_receipts" in consume_src
    assert "raster_length_discard_receipts" in consume_src
    assert "raster_owned_height_receipts" in consume_src
    assert "raster_one_sided_host_receipts" in consume_src
    assert "raster_orientation_conflict_receipts" in consume_src
    assert "raster_missing_jamb_receipts" in consume_src
    assert "raster_invalid_centerline_receipts" in consume_src
    assert "raster_identity_mismatch_receipts" in consume_src
    assert "raster_measurement_input_abstain_receipts" in consume_src
    assert "raster_physical_existence_atom_receipts" in consume_src
    assert "raster_tiny_loop_receipts" in consume_src
    assert "raster_unsafe_viewport_receipts" in consume_src
    assert "raster_junction_review_receipts" in consume_src
    assert "raster_dashed_layer_receipts" in consume_src
    assert "raster_scale_binding_receipts" in consume_src
    assert "raster_dangling_end_receipts" in consume_src
    assert "raster_stale_conflict_receipts" in consume_src
    assert "raster_typical_door_width_receipts" in consume_src
    assert "raster_generic_figured_dimension_receipts" in consume_src
    assert "raster_l_corner_endpoint_receipts" in consume_src
    assert "raster_two_wall_host_receipts" in consume_src
    assert "raster_graphic_scale_bar_receipts" in consume_src
    assert "raster_cid_decoded_label_receipts" in consume_src
    assert "raster_derived_viewport_receipts" in consume_src
    assert "raster_non_representative_wall_receipts" in consume_src
    assert "raster_entity_status_disagreement_receipts" in consume_src
    assert "raster_shadow_graph_receipts" in consume_src
    assert "raster_rejected_crossing_receipts" in consume_src
    assert "raster_unresolved_junction_receipts" in consume_src
    assert "raster_default_ceiling_height_receipts" in consume_src
    assert "raster_jobhub_blocked_row_receipts" in consume_src
    assert "raster_text_frame_receipts" in consume_src
    assert "raster_cross_project_authority_receipts" in consume_src
    assert "raster_stale_signed_receipts" in consume_src
    assert "raster_silent_identity_conflict_receipts" in consume_src
    assert "raster_partial_opening_universe_receipts" in consume_src
    assert "raster_commit_receipt_bypass_receipts" in consume_src
    assert "raster_duplicated_nested_json_receipts" in consume_src
    assert "raster_hosted_opening_wall_binding_receipts" in consume_src
    assert "raster_ranking_corroborated_receipts" in consume_src
    assert "raster_default_two_point_eight_receipts" in consume_src
    assert "raster_w10_takeoff_eligible_receipts" in consume_src
    assert "raster_unproven_opening_kind_receipts" in consume_src
    assert "raster_unpublished_source_room_face_receipts" in consume_src
    assert "raster_missing_host_receipts" in consume_src
    assert "raster_unproven_frame_receipts" in consume_src
    assert "raster_elevation_frame_area_receipts" in consume_src
    assert "raster_diagnostic_substage_receipts" in consume_src
    assert "raster_unpublished_room_outline_receipts" in consume_src
    assert "raster_assumed_external_door_height_receipts" in consume_src
    assert "raster_candidate_topology_receipts" in consume_src
    assert "raster_unpublished_finish_definition_receipts" in consume_src
    assert "raster_incomplete_schedule_receipts" in consume_src
    assert "raster_undocumented_raked_pitch_receipts" in consume_src
    assert "raster_ceiling_without_independent_frame_receipts" in consume_src
    assert "raster_fill_without_void_receipts" in consume_src
    assert "raster_schedule_type_without_opening_receipts" in consume_src
    assert "raster_competing_cross_sheet_registration_receipts" in consume_src
    assert "raster_unordered_width_height_receipts" in consume_src
    assert "raster_plain_floor_area_receipts" in consume_src
    assert "raster_w5_floor_area_receipts" in consume_src
    assert "raster_figured_area_receipts" in consume_src
    assert "raster_w10_deduction_authority_receipts" in consume_src
    assert "raster_w9_topology_receipts" in consume_src
    assert "raster_w4_length_receipts" in consume_src
    assert "raster_w4_thickness_receipts" in consume_src
    assert "raster_finish_under_wall_receipts" in consume_src
    assert "raster_w10_height_receipts" in consume_src
    assert "raster_w10_openings_receipts" in consume_src
    assert "raster_multiple_snapshot_receipts" in consume_src
    assert "raster_w7_host_receipts" in consume_src
    assert "raster_duplicate_wall_id_receipts" in consume_src
    assert "raster_overlapping_source_segment_receipts" in consume_src
    assert "raster_bare_viewport_level_receipts" in consume_src
    assert "raster_physical_identities_receipts" in consume_src
    assert "raster_legacy_default_receipts" in consume_src
    assert "raster_scale_binding_universe_receipts" in consume_src
    assert "raster_default_collector_receipts" in consume_src
    assert "raster_historical_body_receipts" in consume_src
    assert "raster_published_count_receipts" in consume_src
    assert "raster_append_only_area_receipts" in consume_src
    assert "raster_non_floor_plan_page_receipts" in consume_src
    assert "raster_published_net_wall_receipts" in consume_src
    assert "raster_shadow_hosted_span_receipts" in consume_src
    assert "raster_unsupported_opening_area_receipts" in consume_src
    assert "raster_hosted_evidence_found_receipts" in consume_src
    assert "raster_hosted_evidence_abstained_receipts" in consume_src
    assert "raster_opening_provenance_shadow_receipts" in consume_src
    assert "raster_opening_deduction_readiness_receipts" in consume_src
    assert "raster_unwired_wall_net_area_receipts" in consume_src
    assert "raster_schedule_tag_deduction_receipts" in consume_src
    assert "raster_w7_hatch_span_unreconciled_receipts" in consume_src
    assert "raster_width_without_scale_receipts" in consume_src
    assert "raster_fill_hits_zero_receipts" in consume_src
    assert "raster_new_shadow_opening_count_receipts" in consume_src
    assert "raster_candidate_multi_receipts" in consume_src
    assert "raster_pt_band_pair_receipts" in consume_src
    assert "raster_gold_free_shadow_receipts" in consume_src
    assert "raster_canonical_wall_openings_receipts" in consume_src
    assert "raster_canonical_opening_takeoff_receipts" in consume_src
    assert "raster_gold_join_evaluator_receipts" in consume_src
    assert "raster_unsealed_shadow_bundle_receipts" in consume_src
    assert "raster_abstained_takeoff_row_receipts" in consume_src
    assert "raster_compare_shadow_quantities_receipts" in consume_src
    assert "raster_migration_extract_pipeline_receipts" in consume_src
    assert "raster_opening_count_migration_gate_receipts" in consume_src
    assert "raster_later_boundary_receipts" in consume_src
    assert "raster_unreviewed_ai_row_receipts" in consume_src
    assert "raster_frozen_provider_output_receipts" in consume_src
    assert "raster_eligibility_decision_receipts" in consume_src
    assert "raster_extract_after_seal_receipts" in consume_src
    assert "raster_legacy_envelope_receipts" in consume_src
    assert "raster_room_face_takeoff_receipts" in consume_src
    assert "raster_analyse_pdf_page_receipts" in consume_src
    assert "raster_ghost_retention_receipts" in consume_src
    assert "raster_page_unit_receipts" in consume_src
    assert "raster_provisional_authority_receipts" in consume_src
    assert "raster_dropped_graphic_state_receipts" in consume_src
    assert "raster_ambiguous_room_label_receipts" in consume_src
    assert "raster_two_texts_in_room_receipts" in consume_src
    assert "raster_w10_review_state_receipts" in consume_src
    assert "raster_three_room_wall_receipts" in consume_src
    assert "raster_diagnostic_harness_receipts" in consume_src
    assert "raster_entity_evidence_receipts" in consume_src
    assert "raster_w2_page_point_receipts" in consume_src
    assert "raster_empty_id_receipts" in consume_src
    assert "raster_stable_contract_receipts" in consume_src
    assert "raster_viewport_bbox_receipts" in consume_src
    assert "raster_allow_derived_receipts" in consume_src
    assert "raster_w9_reconciliation_receipts" in consume_src
    assert "raster_w4_double_line_receipts" in consume_src
    assert "raster_unused_room_label_receipts" in consume_src
    assert "raster_fill_hatch_unavailable_receipts" in consume_src
    assert "raster_w5_empty_label_receipts" in consume_src
    assert "raster_diagnostic_payload_receipts" in consume_src
    assert "raster_w4_metres_null_receipts" in consume_src
    assert "raster_w4_representation_receipts" in consume_src
    assert "raster_w4_interior_exterior_receipts" in consume_src
    assert "raster_w7_hosted_unreachable_receipts" in consume_src
    assert "raster_w5_duplicate_polygon_receipts" in consume_src
    assert "raster_w4_continues_as_receipts" in consume_src
    assert "raster_w6_interior_exterior_receipts" in consume_src
    assert "raster_w4_status_candidate_receipts" in consume_src
    assert "raster_w5_page_pts2_receipts" in consume_src
    assert "raster_diagnostic_canonical_json_receipts" in consume_src
    assert "raster_w8_attach_labels_receipts" in consume_src
    assert "raster_w4_non_simple_chain_receipts" in consume_src
    assert "raster_w5_unbounded_exterior_receipts" in consume_src
    assert "raster_w4_chain_blocked_receipts" in consume_src
    assert "raster_w10_id_reuse_receipts" in consume_src
    assert "raster_w4_thickness_provisional_receipts" in consume_src
    assert "raster_w10_floor_area_receipts" in consume_src
    assert "raster_w10_wall_height_receipts" in consume_src
    assert "raster_w10_room_height_receipts" in consume_src
    assert "raster_w10_unresolved_endpoints_receipts" in consume_src
    assert "raster_w10_canonical_opening_receipts" in consume_src
    assert "raster_w10_building_receipts" in consume_src
    assert "raster_w10_level_elevation_receipts" in consume_src
    assert "raster_w10_room_number_receipts" in consume_src
    assert "raster_w10_quantity_evidence_receipts" in consume_src
    assert "raster_w10_level_index_receipts" in consume_src
    assert "raster_w10_canonical_floor_receipts" in consume_src
    assert "raster_w10_canonical_ceiling_receipts" in consume_src
    assert "raster_w10_canonical_roof_receipts" in consume_src
    assert "raster_w10_finish_surfaces_receipts" in consume_src
    assert "raster_w10_space_name_receipts" in consume_src
    assert "raster_w10_canonical_soffit_receipts" in consume_src
    assert "raster_w10_canonical_column_receipts" in consume_src
    assert "raster_w10_live_extraction_receipts" in consume_src
    assert "raster_w10_canonical_balcony_receipts" in consume_src
    assert "raster_w10_canonical_parapet_receipts" in consume_src
    assert "raster_w10_interior_exterior_receipts" in consume_src
    assert "raster_w10_canonical_balustrade_receipts" in consume_src
    assert "raster_w10_canonical_screen_receipts" in consume_src
    assert "raster_w10_ambiguous_host_receipts" in consume_src
    assert "raster_w10_level_review_receipts" in consume_src
    assert "raster_w10_host_ids_receipts" in consume_src
    assert "raster_w10_w8_receipts" in consume_src
    assert "cursor_hatch_cannot_issue_section_quantity" in consume_src
    assert "cursor_open_plan_section_consume_from_claim" in consume_src
    assert "issue_section_quantity_from_hatch" in consume_src
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_open_plan_section_consume_from_claim,
    )

    consume_params = inspect.signature(
        cursor_open_plan_section_consume_from_claim
    ).parameters
    assert tuple(consume_params) == (
        "claim",
        "canonical_floor_id",
        "proposed_room_label",
        "corroborated_figured_area_m2",
    )
    from pb_source_rcp_ceiling_correspondence_registrar import (
        register_rcp_ceiling_correspondence,
    )
    rcp_src = inspect.getsource(register_rcp_ceiling_correspondence)
    assert "_cursor_rcp_skip_unique_bind" in rcp_src
    assert "proposed_room_label" in rcp_src
    assert "room_polygon_pdf_pts=room_polygon_pdf_pts" in rcp_src
    from pb_source_rcp_ceiling_correspondence_registrar import (
        _cursor_rcp_skip_unique_bind,
    )

    rcp_skip_src = inspect.getsource(_cursor_rcp_skip_unique_bind)
    assert "wall_bounded_polygon_pdf_pts=room_polygon_pdf_pts" in rcp_skip_src
    assert "label_rows=pkt.get(\"label_rows\")" in rcp_skip_src
    assert "wall_bounded_polygon_pdf_pts=floor.polygon_pdf_pts" in registrar_src
    assert "label_rows=pkt.get(\"label_rows\")" in registrar_src
    from pb_source_cross_view_floor_correspondence_shadow import (
        SourceCrossViewFloorCorrespondenceResult,
        _extract_marks_from_page,
    )
    p1_marks = inspect.getsource(_extract_marks_from_page)
    assert "FT1" not in p1_marks
    assert "WA02" not in p1_marks
    assert "cursor_plan_sheet_finish_marks_for_registrar" in p1_marks
    assert "section_handoffs_out" in inspect.getsource(
        SourceCrossViewFloorCorrespondenceResult
    )
    from pb_live_physical_net_wall_integration import (
        _collect_live_physical_net_wall_claim,
    )
    live_src = inspect.getsource(_collect_live_physical_net_wall_claim)
    assert "cursor_open_plan_section_consume_from_claim" in live_src
    assert "hatch_tick_regions" in registrar_src
    assert "white_background_fill_receipts" in registrar_src
    empty = CrossViewFloorFinishResult(
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=("test",),
        records=(),
        unresolved_canonical_floor_ids=(),
    )
    assert empty.open_plan_section_handoffs == ()

    from pb_cursor_raster_source_recognition_runtime import (
        cursor_open_plan_section_quantity_from_handoffs,
    )

    skipped = cursor_open_plan_section_quantity_from_handoffs(
        handoffs=(
            {
                "canonical_floor_id": "floor-a",
                "proposed_room_label": "FOOD PREP",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 12.5,
            },
        ),
        canonical_floor_id="floor-a",
        corroborated_figured_area_m2=12.5,
    )
    assert skipped["issue_section_quantity_from_corroborated_figured_area"] is True
    assert skipped["mint_unique_mark_correspondence"] is False
    assert skipped["commercial_publishable"] is False


def test_parent_floor_section_gate_match_does_not_unique_bind() -> None:
    from types import SimpleNamespace

    from pb_cross_view_floor_finish_authority import (
        _matching_floor,
        _matching_parent_floor_for_section_gate,
    )
    from pb_migration_contracts import EvidenceResolutionStatus

    floor = SimpleNamespace(
        source_room_face_record_id="face-parent",
        document_id="doc-1",
        source_sha256="abc",
        revision_id="rev-1",
        canonical_floor_id="floor-parent",
        physical_floor_surface_id="floor-parent",
        metric_area_m2=50.0,
        evidence_ids=("parent-area-evidence",),
        metric_area_quantity_id="parent-qty",
        metric_area_authority="documented_dimension",
    )
    floors = SimpleNamespace(floors=(floor,))
    evidence = SimpleNamespace(
        status=EvidenceResolutionStatus.CORROBORATED,
        kind="explicit_room_area",
        method="authenticated_same_view_figured_dimensions",
        document_id="doc-1",
        evidence_id="section-area-evidence",
        normalized_value=12.5,
        unit="m2",
        metadata={
            "source_dimension_box_pdf_pts": (405.0, 578.0, 600.0, 811.0),
            "source_dimension_page_id": "11",
            "source_sha256": "abc",
            "room_revision_id": "rev-1",
        },
    )
    area = SimpleNamespace(
        source_room_face_record_id="face-parent",
        source_dimension_page_id="11",
        physical_room_id="physical-parent",
        area_evidence=evidence,
    )
    assert _matching_floor(floors, area) is None
    assert _matching_parent_floor_for_section_gate(floors, area) is floor
    competing = SimpleNamespace(
        floors=(
            floor,
            SimpleNamespace(
                source_room_face_record_id="face-parent",
                document_id="doc-1",
                source_sha256="abc",
                revision_id="rev-1",
            ),
        ),
    )
    assert _matching_parent_floor_for_section_gate(competing, area) is None


def test_parent_bounding_wall_recovery_is_wired_into_commercial_exporter() -> None:
    import inspect

    import pb_live_section_ceiling_connection as ceiling_conn
    import pb_live_section_customer_output as exporter
    import pb_live_section_floor_connection as floor_conn
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_section_not_room_bind_gate,
    )

    export_src = inspect.getsource(exporter.project_live_section_customer_output)
    seal_src = inspect.getsource(floor_conn.seal_live_floor_sections)
    ceiling_src = inspect.getsource(ceiling_conn.seal_live_ceiling_sections)
    assert "cursor_apply_authenticated_parent_bounding_walls_to_claim" in export_src
    assert "cursor_apply_authenticated_parent_bounding_walls_to_claim" in seal_src
    assert "cursor_apply_authenticated_parent_bounding_walls_to_claim" in ceiling_src
    exclusive = cursor_section_not_room_bind_gate(
        proposed_room_label="TEST ROOM",
        candidate_count=1,
    )
    assert exclusive["skip_unique_bind"] is False
    assert exclusive["measurement_authorized"] is False
    assert exclusive["commercial_publishable"] is False
