"""Source-owned legend fixture masking before wall pairing; no source deletion."""
from pb_source_room_trace_acceptance_runtime import classify_architectural_symbol_holes
from pb_source_layer_roles import source_wall_layer_role


def blank_legend_fixture_paths(original, candidates, words, legend_lines):
    if len(original) != len(candidates):
        raise ValueError("source_native_path_identity_length_mismatch")
    ids = legend_fixture_path_ids(original, words, legend_lines)
    blank = {"layer":"", "fill":None, "color":None, "items":()}
    return tuple(blank if i in ids else row for i,row in enumerate(candidates)), tuple(sorted(ids))


def legend_fixture_path_ids(original, words, legend_lines):
    receipts = classify_architectural_symbol_holes((), original, words, legend_lines, discover_fixture_masks=True)
    ids = set()
    for receipt in receipts:
        owners = receipt["source_path_ids"]
        # Never erase an explicitly named wall or an opaque mask that still
        # occludes underlying paint; only exact fixture-owned outline strokes.
        if any(source_wall_layer_role(original[i].get("layer")) is not None for i in owners):
            continue
        ids.update(i for i in owners if original[i].get("fill") is None)
    return frozenset(ids)
