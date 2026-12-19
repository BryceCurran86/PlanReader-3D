"""Cursor four-lane source evidence (shadow) — never measurement authority.

Lanes:
1. Combined physical room perimeter — candidate rings only; never authenticate.
2. Dimension-bearing plan viewports — recognition evidence; never a second scale.
3. Fixture / non-structural removal verification — live blanking chain retention.
4. Cross-sheet registration evidence that protects legitimate walls and openings.

Detection is not measurement. No FIRM, no commercial publish, no Claude ring
producer edits, no Maryborough job-specific branches, no second scale resolver.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

_DENY = {
    "physical_room_authenticated": False,
    "wall_authority": False,
    "host_authenticated": False,
    "frame_authenticated": False,
    "measurement_authorized": False,
    "commercial_publishable": False,
    "registration_authority": False,
    "scale_authority": False,
    "prediction_input": False,
    "takeoff_eligible": False,
    "mutates_canonical_walls_openings_rooms": False,
}


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def combined_physical_room_perimeter_evidence_shadow(
    *,
    rings: Sequence[Mapping[str, Any]] | None = None,
    perimeter_gaps: Sequence[Any] | None = None,
    competing_rings: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Authenticate nothing: report a combined candidate perimeter packet.

    Gaps stay open (never invented walls). Competing rings are retained, not
    resolved by nearest/first/smallest. Status stays CANDIDATE or ABSTAINED.
    """
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_raster_room_perimeter_gaps_are_not_walls,
    )

    retained: list[dict[str, Any]] = []
    abstained: list[dict[str, Any]] = []
    for raw in rings or ():
        if not isinstance(raw, Mapping):
            continue
        row = dict(raw)
        poly = row.get("polygon_pdf_pts") or row.get("ring_pdf_pts")
        status = str(row.get("status") or "CANDIDATE").upper()
        row["physical_room_authenticated"] = False
        row["wall_authority"] = False
        row["measurement_authorized"] = False
        row["commercial_publishable"] = False
        if poly is None or status == "ABSTAINED":
            row["status"] = "ABSTAINED"
            row["reason"] = str(row.get("reason") or "room_perimeter_unproven")
            abstained.append(row)
            continue
        row["status"] = "CANDIDATE"
        row["reason"] = str(row.get("reason") or "combined_room_perimeter_candidate")
        retained.append(row)
        if len(retained) >= 256:
            break

    for raw in competing_rings or ():
        if not isinstance(raw, Mapping):
            continue
        row = dict(raw)
        row["status"] = "ABSTAINED"
        row["reason"] = str(row.get("reason") or "competing_room_perimeter_retained")
        row["physical_room_authenticated"] = False
        row["pick_winner"] = False
        abstained.append(row)
        if len(abstained) >= 256:
            break

    gap_packet = cursor_raster_room_perimeter_gaps_are_not_walls(perimeter_gaps)
    return _deny(
        lane="combined_physical_room_perimeter",
        status=(
            "CANDIDATE"
            if retained and not abstained
            else ("ABSTAINED" if not retained else "CANDIDATE")
        ),
        reason=(
            "combined_physical_room_perimeter_candidates_only"
            if retained
            else "no_authenticated_combined_room_perimeter"
        ),
        candidate_rings=retained,
        abstained_rings=abstained,
        perimeter_gaps=gap_packet,
        physical_room_authenticated=False,
        invents_gap_walls=False,
        pick_winner=False,
    )


def dimension_bearing_plan_viewport_evidence_shadow(
    viewports: Sequence[Mapping[str, Any]] | None = None,
    *,
    dimension_observation_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Recognise viewports that carry dimension witnesses — never bind scale.

    Ownership of scale remains ``pb_viewport_scale_binding.bind_viewport_scale``.
    A dimension-bearing viewport is typed evidence only.
    """
    dim_ids = {
        str(i)
        for i in (dimension_observation_ids or ())
        if type(i) is str and i.strip()
    }
    bearing: list[dict[str, Any]] = []
    non_bearing: list[dict[str, Any]] = []
    for raw in viewports or ():
        if not isinstance(raw, Mapping):
            continue
        row = dict(raw)
        owned = row.get("dimension_observation_ids") or row.get("source_observation_ids") or ()
        owned_ids = {str(i) for i in owned if type(i) is str and i.strip()}
        has_dim_flag = bool(row.get("has_figured_dimensions") or row.get("dimension_bearing"))
        intersects = bool(owned_ids & dim_ids) if dim_ids else bool(owned_ids) or has_dim_flag
        row["dimension_bearing"] = intersects
        row["scale_authority"] = False
        row["measurement_authorized"] = False
        row["commercial_publishable"] = False
        row["requires_bind_viewport_scale"] = True
        if intersects:
            bearing.append(row)
        else:
            non_bearing.append(row)
        if len(bearing) + len(non_bearing) >= 256:
            break

    return _deny(
        lane="dimension_bearing_plan_viewports",
        status="CANDIDATE" if bearing else "ABSTAINED",
        reason=(
            "dimension_bearing_viewports_recognised_not_scaled"
            if bearing
            else "no_dimension_bearing_plan_viewport"
        ),
        dimension_bearing_viewports=bearing,
        non_dimension_bearing_viewports=non_bearing,
        scale_resolver="pb_viewport_scale_binding.bind_viewport_scale",
        second_scale_resolver=False,
        scale_authority=False,
    )


def verify_fixture_nonstructural_removal_chain(
    original: Sequence[Mapping[str, Any]],
    *,
    words: Sequence[Any] = (),
    legend_lines: Sequence[str] = (),
) -> dict[str, Any]:
    """Run the live preview blanking order and prove protected ink survives.

    Blanking order matches ``source_native_trace_preview`` hygiene:
    legend fixtures → named nonstructural → anonymous drafting → grouped
    nonstructural → wall-mounted diagonal boxes.
    """
    from pb_source_fixture_wall_scope import blank_legend_fixture_paths
    from pb_source_grouped_trace_filter import blank_grouped_nonstructural_paths
    from pb_source_structural_cleanup import (
        anonymous_drafting_path_groups,
        blank_anonymous_drafting_paths,
        blank_named_nonstructural_paths,
    )
    from pb_wall_mounted_symbol_ink_shadow import without_wall_mounted_diagonal_boxes

    if type(original) not in (list, tuple):
        raise TypeError("original drawings require a sequence")
    # Legend/fixture classifiers expect fitz word tuples (index 4 = text).
    # Mapping-shaped native words must not reach w[4] KeyError paths.
    safe_words: list[Any] = []
    for word in (() if words is None else words):
        if isinstance(word, Mapping):
            continue
        if isinstance(word, Sequence) and not isinstance(word, (str, bytes)) and len(word) >= 5:
            safe_words.append(word)
    words = tuple(safe_words)
    legend_lines = () if legend_lines is None else tuple(legend_lines)
    baseline = tuple(dict(row) for row in original)
    protected = [
        i
        for i, row in enumerate(baseline)
        if str(row.get("layer") or "").upper()
        in {"WALL", "A-WALL", "DOOR", "WINDOW", "GLAZING", "A-DOOR", "A-GLAZ"}
        or "WALL" in str(row.get("layer") or "").upper()
        or "DOOR" in str(row.get("layer") or "").upper()
        or "WINDOW" in str(row.get("layer") or "").upper()
    ]

    stage = baseline
    counts: dict[str, Any] = {}
    stage, counts["legend_fixture"] = blank_legend_fixture_paths(
        baseline, stage, words, list(legend_lines),
    )
    stage, counts["named_nonstructural"] = blank_named_nonstructural_paths(baseline, stage)
    groups = anonymous_drafting_path_groups(baseline, words)
    stage, counts["anonymous_drafting"] = blank_anonymous_drafting_paths(baseline, stage, groups)
    strict = stage
    stage_strict, stage, counts["grouped_nonstructural"] = blank_grouped_nonstructural_paths(
        baseline, strict, stage, words,
    )
    del stage_strict
    before_symbol = stage
    stage = without_wall_mounted_diagonal_boxes(stage)
    counts["wall_mounted_diagonal_boxes"] = sum(
        bool(a.get("items")) and not b.get("items")
        for a, b in zip(before_symbol, stage)
    )

    retained_protected = [
        i for i in protected if i < len(stage) and stage[i].get("items")
    ]
    retained_protected_set = set(retained_protected)
    lost_protected = [i for i in protected if i not in retained_protected_set]
    return _deny(
        lane="fixture_nonstructural_removal_verification",
        status="CANDIDATE" if not lost_protected else "ABSTAINED",
        reason=(
            "protected_walls_openings_retained_after_fixture_removal"
            if not lost_protected
            else "protected_wall_or_opening_blanked"
        ),
        blanking_counts=counts,
        protected_path_indices=tuple(protected),
        retained_protected_path_indices=tuple(retained_protected),
        lost_protected_path_indices=tuple(lost_protected),
        output_path_count=len(stage),
        input_path_count=len(baseline),
        path_index_length_preserved=len(stage) == len(baseline),
    )


def cross_sheet_registration_protects_walls_openings_evidence(
    *,
    registrations: Sequence[Mapping[str, Any]] | None = None,
    wall_native_path_indices: Sequence[int] | None = None,
    opening_native_path_indices: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Supply cross-sheet registration evidence without overwriting walls/openings.

    Competing registrations stay non-FIRM. Protected native path indices are
    listed so consumers cannot silently replace legitimate wall/opening ink.
    """
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_competing_cross_sheet_registration_is_not_firm,
    )

    competing = cursor_competing_cross_sheet_registration_is_not_firm(registrations)
    walls = tuple(
        i for i in (wall_native_path_indices or ()) if type(i) is int and i >= 0
    )
    openings = tuple(
        i for i in (opening_native_path_indices or ()) if type(i) is int and i >= 0
    )
    protected = tuple(sorted(set(walls) | set(openings)))
    conflicted = []
    for raw in registrations or ():
        if not isinstance(raw, Mapping):
            continue
        claimed = raw.get("overwrite_native_path_indices") or raw.get("native_path_indices") or ()
        claimed_ids = {i for i in claimed if type(i) is int and i >= 0}
        hit = claimed_ids & set(protected)
        if hit:
            conflicted.append(
                {
                    "reason": "registration_claims_protected_wall_or_opening_paths",
                    "protected_path_indices": tuple(sorted(hit)),
                    "registration_authority": False,
                    "wall_authority": False,
                }
            )

    return _deny(
        lane="cross_sheet_registration_protects_walls_openings",
        status="ABSTAINED" if conflicted or len(list(registrations or ())) > 1 else (
            "CANDIDATE" if registrations else "ABSTAINED"
        ),
        reason=(
            "cross_sheet_registration_blocked_on_protected_paths"
            if conflicted
            else (
                "competing_cross_sheet_registration_retained"
                if len(list(registrations or ())) > 1
                else (
                    "single_cross_sheet_registration_candidate_not_firm"
                    if registrations
                    else "no_cross_sheet_registration_evidence"
                )
            )
        ),
        competing_registration=competing,
        protected_wall_native_path_indices=walls,
        protected_opening_native_path_indices=openings,
        protected_native_path_indices=protected,
        registration_conflicts_on_protected_paths=conflicted,
        registration_authority=False,
        overwrites_walls_or_openings=False,
    )


def cu_task_overlays_from_four_lane_evidence(
    packet: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    """Map four-lane evidence to CU41–50 / CU71–74 overlay receipts.

    Never grants scale, room, wall, host or commercial authority.
    """
    if not isinstance(packet, Mapping):
        return {}
    overlays: dict[str, dict[str, Any]] = {}
    perimeter = packet.get("combined_physical_room_perimeter") or {}
    if isinstance(perimeter, Mapping) and perimeter.get("candidate_rings"):
        overlays["CU31"] = {
            "status": "CANDIDATE",
            "reason": "combined_physical_room_perimeter_candidates_not_authenticated",
            "n": len(perimeter.get("candidate_rings") or ()),
        }

    removal = packet.get("fixture_nonstructural_removal") or {}
    if isinstance(removal, Mapping):
        counts = removal.get("blanking_counts") or {}
        retained = tuple(removal.get("retained_protected_path_indices") or ())
        lost = tuple(removal.get("lost_protected_path_indices") or ())
        if lost:
            overlays["CU49"] = {
                "status": "ABSTAINED",
                "reason": "protected_wall_or_opening_blanked_by_fixture_removal",
                "n": len(lost),
            }
            overlays["CU50"] = {
                "status": "ABSTAINED",
                "reason": "structural_retention_failed_after_fixture_filtering",
                "n": len(lost),
            }
        elif removal.get("status") == "CANDIDATE" and retained:
            overlays["CU49"] = {
                "status": "CANDIDATE",
                "reason": "fixture_removal_verified_short_walls_and_frames_retained",
                "n": len(retained),
            }
            overlays["CU50"] = {
                "status": "CANDIDATE",
                "reason": "structural_retention_verified_after_live_blanking_chain",
                "n": len(retained),
            }
        blanked_any = any(
            (isinstance(v, int) and v > 0)
            or (isinstance(v, (tuple, list, dict)) and len(v) > 0)
            for v in (counts.values() if isinstance(counts, Mapping) else ())
        )
        if blanked_any and not lost:
            overlays.setdefault(
                "CU41",
                {
                    "status": "CANDIDATE",
                    "reason": "nonstructural_drawings_blanked_walls_retained_by_live_chain",
                    "n": int(counts.get("named_nonstructural") or 0)
                    if type(counts.get("named_nonstructural")) is int
                    else len(counts.get("named_nonstructural") or ()),
                },
            )
            overlays.setdefault(
                "CU44",
                {
                    "status": "CANDIDATE",
                    "reason": "anonymous_dimension_drafting_blanked_separately_from_walls",
                    "n": len((counts.get("anonymous_drafting") or {}).get("dimension_ink") or ())
                    if isinstance(counts.get("anonymous_drafting"), Mapping)
                    else 0,
                },
            )
            overlays.setdefault(
                "CU45",
                {
                    "status": "CANDIDATE",
                    "reason": "annotation_leader_or_sheet_frame_blanked_separately_from_walls",
                    "n": 1,
                },
            )

    viewports = packet.get("dimension_bearing_plan_viewports") or {}
    if isinstance(viewports, Mapping):
        bearing = list(viewports.get("dimension_bearing_viewports") or ())
        # CU71–73 remain non-authoritative: recognition / deferral only.
        overlays["CU71"] = {
            "status": "CANDIDATE",
            "reason": "graphic_scale_evidence_defers_to_existing_scale_authority",
            "n": 0,
        }
        overlays["CU72"] = {
            "status": "CANDIDATE" if bearing else "ABSTAINED",
            "reason": (
                "dimension_bearing_viewport_recognised_requires_bind_viewport_scale"
                if bearing
                else "no_dimension_bearing_plan_viewport"
            ),
            "n": len(bearing),
        }
        overlays["CU73"] = {
            "status": "CANDIDATE" if bearing else "ABSTAINED",
            "reason": (
                "figured_dimension_witnesses_retained_not_a_second_scale_resolver"
                if bearing
                else "no_figured_dimension_witnesses_for_local_scale"
            ),
            "n": len(bearing),
        }

    cross = packet.get("cross_sheet_registration_protects_walls_openings") or {}
    if isinstance(cross, Mapping) and (
        cross.get("protected_native_path_indices")
        or cross.get("competing_registration")
        or registrations_present(cross)
    ):
        overlays["CU74"] = {
            "status": str(cross.get("status") or "ABSTAINED"),
            "reason": str(
                cross.get("reason")
                or "cross_sheet_registration_protects_walls_openings"
            ),
            "n": len(cross.get("protected_native_path_indices") or ()),
        }
    return overlays


def registrations_present(cross: Mapping[str, Any]) -> bool:
    competing = cross.get("competing_registration") or {}
    if not isinstance(competing, Mapping):
        return False
    rows = competing.get("raster_competing_cross_sheet_registration_receipts") or ()
    return bool(rows)


def opening_host_and_room_cu_overlays(
    *,
    unique_host_count: int = 0,
    ambiguous_host_count: int = 0,
    window_count: int = 0,
    opening_count: int = 0,
    duplicate_opening_ids: bool = False,
    doorway_closure_count: int = 0,
    ring_count: int = 0,
    narrow_cavity_ring_count: int = 0,
    kind_token_count: int = 0,
    mm_dimension_token_count: int = 0,
) -> dict[str, dict[str, Any]]:
    """CU51–62 candidate overlays from opening/host/room evidence. Never FIRM."""
    overlays: dict[str, dict[str, Any]] = {}
    if unique_host_count > 0:
        overlays["CU51"] = {
            "status": "CANDIDATE",
            "reason": (
                "unique_door_hosts_retained_ambiguous_hosts_listed_separately"
                if ambiguous_host_count
                else "door_openings_bound_to_unique_structural_hosts_not_firm"
            ),
            "n": int(unique_host_count),
        }
    elif ambiguous_host_count > 0:
        overlays["CU51"] = {
            "status": "ABSTAINED",
            "reason": "door_opening_hosts_ambiguous_retained_not_resolved_by_nearest",
            "n": int(ambiguous_host_count),
        }

    if window_count > 0:
        overlays["CU52"] = {
            "status": "CANDIDATE",
            "reason": "window_openings_recovered_hosts_not_firm",
            "n": int(window_count),
        }

    if opening_count > 0 and mm_dimension_token_count > 0:
        overlays["CU54"] = {
            "status": "CANDIDATE",
            "reason": "opening_dimension_tokens_retained_endpoints_not_firm_authority",
            "n": int(mm_dimension_token_count),
        }

    if kind_token_count > 0:
        overlays["CU55"] = {
            "status": "CANDIDATE",
            "reason": "opening_kind_tokens_retained_separately_not_kind_authority",
            "n": int(kind_token_count),
        }

    if opening_count > 0 and not duplicate_opening_ids:
        overlays["CU60"] = {
            "status": "CANDIDATE",
            "reason": "opening_identities_unique_connected_without_duplicates_not_firm",
            "n": int(opening_count),
        }
    elif duplicate_opening_ids:
        overlays["CU60"] = {
            "status": "ABSTAINED",
            "reason": "opening_identities_duplicate_not_published",
            "n": int(opening_count),
        }

    if doorway_closure_count > 0:
        overlays["CU61"] = {
            "status": "CANDIDATE",
            "reason": "doorway_gap_closures_topology_only_not_physical_room_authority",
            "n": int(doorway_closure_count),
        }

    if ring_count > 1 and narrow_cavity_ring_count > 0:
        overlays["CU62"] = {
            "status": "ABSTAINED",
            "reason": "narrow_room_vs_wall_cavity_ambiguous_candidates_retained",
            "n": int(ring_count),
        }
    elif ring_count == 1:
        overlays["CU62"] = {
            "status": "CANDIDATE",
            "reason": "single_ring_no_false_cavity_confusion",
            "n": 1,
        }
    return overlays


def nonstructural_pattern_cu_overlays(
    *,
    green_hatch_or_legend_count: int = 0,
    structural_glazing_count: int = 0,
    decorative_glazing_count: int = 0,
    retained_wall_path_count: int = 0,
    repeated_pattern_count: int = 0,
) -> dict[str, dict[str, Any]]:
    """CU46–48 hatch / glazing / repeated-pattern overlays. Never FIRM."""
    overlays: dict[str, dict[str, Any]] = {}

    if green_hatch_or_legend_count > 0:
        overlays["CU46"] = {
            "status": "CANDIDATE",
            "reason": "green_hatched_work_and_equipment_excluded_colour_not_authority",
            "n": int(green_hatch_or_legend_count),
        }
    else:
        overlays["CU46"] = {
            "status": "ABSTAINED",
            "reason": "no_green_hatch_or_legend_exclusion_evidence",
            "n": 0,
        }

    if structural_glazing_count > 0 and retained_wall_path_count > 0:
        if decorative_glazing_count > 0:
            overlays["CU47"] = {
                "status": "CANDIDATE",
                "reason": (
                    "structural_and_decorative_glazing_candidates_retained_separately"
                    "_colour_not_authority"
                ),
                "n": int(structural_glazing_count + decorative_glazing_count),
            }
        else:
            overlays["CU47"] = {
                "status": "CANDIDATE",
                "reason": "structural_glazing_hosts_distinct_from_decorative_equipment_glazing_not_firm",
                "n": int(structural_glazing_count),
            }
    elif decorative_glazing_count > 0:
        overlays["CU47"] = {
            "status": "ABSTAINED",
            "reason": "decorative_glazing_only_structural_hosts_not_authenticated",
            "n": int(decorative_glazing_count),
        }
    else:
        overlays["CU47"] = {
            "status": "ABSTAINED",
            "reason": "structural_vs_decorative_glazing_not_authenticated",
            "n": 0,
        }

    if repeated_pattern_count > 0:
        overlays["CU48"] = {
            "status": "CANDIDATE",
            "reason": "repeated_nonstructural_drafting_patterns_excluded_not_firm",
            "n": int(repeated_pattern_count),
        }
    else:
        overlays["CU48"] = {
            "status": "ABSTAINED",
            "reason": "no_repeated_nonstructural_drafting_patterns",
            "n": 0,
        }
    return overlays


def opening_kind_detail_cu_overlays(
    *,
    opening_count: int = 0,
    mm_dimension_token_count: int = 0,
    swing_path_evidence_count: int = 0,
    cavity_slider_count: int = 0,
    surface_slider_count: int = 0,
    hinged_count: int = 0,
    robe_slider_count: int = 0,
    window_count: int = 0,
    micro_gap_count: int = 0,
    fixture_false_opening_count: int = 0,
) -> dict[str, dict[str, Any]]:
    """CU53–59 opening-kind detail overlays. Never FIRM / host authority."""
    overlays: dict[str, dict[str, Any]] = {}

    if opening_count > 0 and (swing_path_evidence_count > 0 or mm_dimension_token_count > 0):
        overlays["CU53"] = {
            "status": "CANDIDATE",
            "reason": "door_widths_from_swing_path_or_mm_dimensions_not_defaults_not_firm",
            "n": int(max(swing_path_evidence_count, mm_dimension_token_count)),
        }

    kind_flags = sum(
        1 for n in (cavity_slider_count, surface_slider_count, hinged_count) if n > 0
    )
    if kind_flags >= 2:
        overlays["CU55"] = {
            "status": "CANDIDATE",
            "reason": "cavity_surface_slider_and_hinged_kinds_retained_separately_not_firm",
            "n": int(kind_flags),
        }
    elif opening_count > 0 and kind_flags == 1:
        overlays["CU55"] = {
            "status": "ABSTAINED",
            "reason": "single_door_kind_observed_competing_kinds_not_authenticated",
            "n": 1,
        }

    if robe_slider_count > 0:
        overlays["CU56"] = {
            "status": "CANDIDATE",
            "reason": "robe_sliding_doors_recognised_independently_of_hinged_rules_not_firm",
            "n": int(robe_slider_count),
        }

    if hinged_count > 0 and swing_path_evidence_count > 0:
        overlays["CU57"] = {
            "status": "CANDIDATE",
            "reason": "hinged_door_position_and_swing_from_original_geometry_not_firm",
            "n": int(hinged_count),
        }

    if window_count > 0 and mm_dimension_token_count > 0:
        overlays["CU58"] = {
            "status": "CANDIDATE",
            "reason": "window_figured_dimensions_retained_not_height_sill_authority",
            "n": int(window_count),
        }
    elif window_count > 0:
        overlays["CU58"] = {
            "status": "ABSTAINED",
            "reason": "window_width_height_sill_require_schedule_and_elevation_evidence",
            "n": int(window_count),
        }

    false_n = int(micro_gap_count) + int(fixture_false_opening_count)
    if false_n > 0:
        overlays["CU59"] = {
            "status": "CANDIDATE",
            "reason": "false_openings_from_micro_gaps_and_fixture_geometry_excluded_not_firm",
            "n": false_n,
        }
    return overlays


def max02a_fixture_removal_assist_receipt(
    *,
    fixture_removal: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Cursor → MAX02A assist: fixture blanking evidence, never wall authority."""
    packet = fixture_removal if isinstance(fixture_removal, Mapping) else {}
    retained = tuple(packet.get("retained_protected_path_indices") or ())
    lost = tuple(packet.get("lost_protected_path_indices") or ())
    status = "ABSTAINED"
    reason = "no_fixture_removal_packet_for_max02a_assist"
    if lost:
        status = "ABSTAINED"
        reason = "protected_paths_lost_during_fixture_removal_max02a_blocked"
    elif packet.get("status") == "CANDIDATE" and retained:
        status = "CANDIDATE"
        reason = "fixture_symbol_dimension_annotation_blanked_walls_retained_for_max02a"
    elif packet:
        status = str(packet.get("status") or "ABSTAINED")
        reason = str(packet.get("reason") or "fixture_removal_assist_incomplete")
    return _deny(
        lane="max02a_fixture_removal_assist",
        status=status,
        reason=reason,
        n=len(retained),
        lost_protected_path_count=len(lost),
        wall_authority=False,
        host_authenticated=False,
        measurement_authorized=False,
        commercial_publishable=False,
        assists="MAX02A",
        consumer="pb_new_source_trace_preview.source_native_trace_preview",
    )


def floor_section_and_ceiling_cu_overlays(
    *,
    section_label_count: int = 0,
    floor_finish_label_count: int = 0,
    invents_gap_walls: bool = False,
    perimeter_gap_count: int = 0,
    mm_dimension_token_count: int = 0,
    opening_count: int = 0,
    source_identity_present: bool = False,
    elevation_or_section_height_token_count: int = 0,
    rcp_token_count: int = 0,
    ceiling_feature_token_count: int = 0,
) -> dict[str, dict[str, Any]]:
    """CU63–70 / CU75–79 floor + ceiling overlays. Never FIRM or commercial."""
    overlays: dict[str, dict[str, Any]] = {}

    if section_label_count > 1:
        overlays["CU63"] = {
            "status": "CANDIDATE",
            "reason": "open_plan_functional_sections_grouped_under_physical_parent_not_firm",
            "n": int(section_label_count),
        }
    elif section_label_count == 1:
        overlays["CU63"] = {
            "status": "ABSTAINED",
            "reason": "single_section_label_insufficient_for_open_plan_parent_grouping",
            "n": 1,
        }

    if invents_gap_walls:
        overlays["CU64"] = {
            "status": "ABSTAINED",
            "reason": "invented_dividing_walls_blocked_for_independent_floor_sections",
            "n": int(perimeter_gap_count),
        }
    elif perimeter_gap_count > 0 or section_label_count > 0:
        overlays["CU64"] = {
            "status": "CANDIDATE",
            "reason": "independent_floor_finish_sections_without_invented_dividing_walls",
            "n": int(max(perimeter_gap_count, section_label_count)),
        }

    if floor_finish_label_count > 0:
        overlays["CU65"] = {
            "status": "CANDIDATE",
            "reason": "floor_finish_labels_bound_without_duplicate_unique_bind_not_firm",
            "n": int(floor_finish_label_count),
        }

    if mm_dimension_token_count > 0:
        overlays["CU66"] = {
            "status": "CANDIDATE",
            "reason": "floor_measurements_from_authenticated_figured_dimensions_not_firm",
            "n": int(mm_dimension_token_count),
        }

    overlays["CU67"] = {
        "status": "ABSTAINED",
        "reason": "inside_plasterboard_allowance_not_measurement_authority",
        "n": 0,
    }

    if opening_count > 0:
        overlays["CU68"] = {
            "status": "CANDIDATE",
            "reason": "floor_exclusions_penetrations_holes_from_authenticated_openings_not_firm",
            "n": int(opening_count),
        }

    overlays["CU69"] = {
        "status": "ABSTAINED",
        "reason": "independently_measured_floor_sections_not_commercially_publishable",
        "n": int(section_label_count),
    }

    if source_identity_present:
        overlays["CU70"] = {
            "status": "CANDIDATE",
            "reason": "original_source_floor_room_identity_fields_retained_not_firm",
            "n": 1,
        }

    if elevation_or_section_height_token_count > 0:
        overlays["CU75"] = {
            "status": "CANDIDATE",
            "reason": "ceiling_height_tokens_retained_section_elevation_not_firm_authority",
            "n": int(elevation_or_section_height_token_count),
        }
    else:
        overlays["CU75"] = {
            "status": "ABSTAINED",
            "reason": "ceiling_heights_require_section_or_elevation_evidence",
            "n": 0,
        }

    if rcp_token_count > 0:
        overlays["CU76"] = {
            "status": "ABSTAINED",
            "reason": "rcp_ceiling_boundaries_retained_not_independent_section_m2",
            "n": int(rcp_token_count),
        }
    else:
        overlays["CU76"] = {
            "status": "ABSTAINED",
            "reason": "rcp_ceiling_boundaries_not_independent_section_m2",
            "n": 0,
        }

    if ceiling_feature_token_count > 0:
        overlays["CU77"] = {
            "status": "ABSTAINED",
            "reason": "flat_raked_pitched_feature_ceiling_tokens_retained_not_quantity_authority",
            "n": int(ceiling_feature_token_count),
        }
    else:
        overlays["CU77"] = {
            "status": "ABSTAINED",
            "reason": "flat_raked_pitched_feature_ceilings_not_quantity_authority",
            "n": 0,
        }

    overlays["CU78"] = {
        "status": "ABSTAINED",
        "reason": "net_wall_opening_deduction_finish_ownership_unpublished",
        "n": int(opening_count),
    }
    overlays["CU79"] = {
        "status": "ABSTAINED",
        "reason": "validated_quantities_not_promoted_to_commercial_output_this_replay",
        "n": 0,
    }
    return overlays


def cu80_frozen120_readiness_receipt(
    *,
    structural_count: int = 0,
    face_count: int = 0,
    opening_count: int = 0,
) -> dict[str, Any]:
    """CU80 readiness: local bundle probe only — never an official score."""
    import os
    from pathlib import Path

    roots = []
    env = os.environ.get("PLANREADER_BENCHMARK_INPUT_BUNDLE", "").strip()
    if env:
        roots.append(Path(env).expanduser())
    roots.append(Path.home() / "PlanReader" / "benchmark-inputs")
    bundle = next((p for p in roots if p.is_dir()), None)
    source_n = 0
    map_n = 0
    if bundle is not None:
        sources = bundle / "sources"
        maps = bundle / "identity-maps"
        if sources.is_dir():
            source_n = sum(1 for p in sources.glob("*.pdf") if p.is_file())
        if maps.is_dir():
            map_n = sum(1 for p in maps.glob("*.identity_map.json") if p.is_file())
    ready = bundle is not None and source_n > 0 and map_n > 0
    return _deny(
        lane="cu80_frozen120_readiness",
        status="CANDIDATE",
        reason=(
            "local_benchmark_input_bundle_present_not_an_official_frozen120_score"
            if ready
            else "original_source_regression_runtime_memory_not_a_frozen120_score"
        ),
        n=int(structural_count) + int(face_count) + int(opening_count),
        local_bundle_present=bool(bundle is not None),
        local_source_pdf_count=int(source_n),
        local_identity_map_count=int(map_n),
        official_frozen120_score=False,
        official_suite_result=None,
        requires_offline_fresh_extraction=True,
        official_score_blocker=(
            "requires_disconnected_network_fresh_extraction_via_"
            "tools.run_frozen120_owner_benchmark"
        ),
        accuracy_points_unlocked=False,
    )


def cursor_four_lane_source_evidence_packet(
    *,
    rings: Sequence[Mapping[str, Any]] | None = None,
    perimeter_gaps: Sequence[Any] | None = None,
    competing_rings: Sequence[Mapping[str, Any]] | None = None,
    viewports: Sequence[Mapping[str, Any]] | None = None,
    dimension_observation_ids: Sequence[str] | None = None,
    drawings: Sequence[Mapping[str, Any]] | None = None,
    words: Sequence[Any] = (),
    legend_lines: Sequence[str] = (),
    registrations: Sequence[Mapping[str, Any]] | None = None,
    wall_native_path_indices: Sequence[int] | None = None,
    opening_native_path_indices: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Bundle the four Cursor evidence lanes. Never FIRM."""
    removal = (
        verify_fixture_nonstructural_removal_chain(
            drawings, words=words, legend_lines=legend_lines,
        )
        if drawings is not None
        else _deny(
            lane="fixture_nonstructural_removal_verification",
            status="ABSTAINED",
            reason="no_drawings_supplied_for_fixture_removal_verification",
        )
    )
    return _deny(
        lane="cursor_four_lane_source_evidence",
        combined_physical_room_perimeter=combined_physical_room_perimeter_evidence_shadow(
            rings=rings,
            perimeter_gaps=perimeter_gaps,
            competing_rings=competing_rings,
        ),
        dimension_bearing_plan_viewports=dimension_bearing_plan_viewport_evidence_shadow(
            viewports,
            dimension_observation_ids=dimension_observation_ids,
        ),
        fixture_nonstructural_removal=removal,
        cross_sheet_registration_protects_walls_openings=(
            cross_sheet_registration_protects_walls_openings_evidence(
                registrations=registrations,
                wall_native_path_indices=wall_native_path_indices,
                opening_native_path_indices=opening_native_path_indices,
            )
        ),
    )
