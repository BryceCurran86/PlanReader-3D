"""Source-owned nonstructural groups for wall topology, never quantity deletion."""
from pb_source_fixture_layer_scope import explicit_equipment_layer
from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
from pb_source_room_trace_acceptance_runtime import recover_native_annotation_leader_paths

def grouped_nonstructural_path_ids(drawings, words):
    # Anonymous drafting recovery uses the complete original stroke graph;
    # mixed/explicit structural layers are never eligible for this exclusion.
    def eligible(i):
        row = drawings[i]
        return (not str(row.get("layer") or "").strip()
                and row.get("type") == "s" and row.get("fill") is None
                and 0 < (row.get("width") or 0) <= .65
                and len(row.get("items") or ()) == 1)
    return {
        "equipment_layer": frozenset(i for i,r in enumerate(drawings) if explicit_equipment_layer(r)),
        "dimension_ink": frozenset(i for i in recover_ticked_dimension_ink(drawings) if eligible(i)),
        "annotation_leader": frozenset(i for i in recover_native_annotation_leader_paths(drawings, words) if eligible(i)),
    }

def apply_grouped_trace_filter(candidates, groups):
    blank = {"layer":"","fill":None,"color":None,"items":()}
    out = list(candidates)
    counts = {}
    for name, ids in groups.items():
        counts[name] = 0
        for i in sorted(ids):
            if not 0 <= i < len(out):
                raise ValueError("source_native_path_identity_length_mismatch")
            if out[i].get("items"):
                counts[name] += 1
                out[i] = blank
    return tuple(out), counts


def blank_grouped_nonstructural_paths(original, strict, expanded, words):
    """Apply one original-source classification to both offset-preserving masks."""
    if len(original) != len(strict) or len(original) != len(expanded):
        return tuple(strict), tuple(expanded), {}
    from pb_source_sheet_frame_roles_shadow import source_sheet_frame_nonwall_path_ids
    groups = grouped_nonstructural_path_ids(original, words)
    groups["sheet_rules"] = source_sheet_frame_nonwall_path_ids(original, words)
    strict, _ = apply_grouped_trace_filter(strict, groups)
    expanded, counts = apply_grouped_trace_filter(expanded, groups)
    return strict, expanded, counts
