"""Source-index-preserving exclusion of explicitly nonstructural CAD layers."""
from pb_source_layer_roles import source_wall_layer_role, layer_words

_NONSTRUCTURAL = frozenset("furniture furnishings sanitary plumbing fixtures fixture equipment cabinetry joinery grid grids setout hatch hatching landscape landscaping kerb curbing annotation annotations dimension dimensions".split())
_PROTECTED = frozenset("wall walls structural structure column columns door doors window windows glazing opening openings jamb jambs".split())

def explicitly_nonwall_layer(layer):
    """Reject explicitly named non-wall ink in the wall mask, not the original
    drawing inventory. Structural slab outlines and MEP services are not
    wall bodies. Preserve wall/opening/column ownership and unknown layers."""
    tokens=set(layer_words(layer))
    if source_wall_layer_role(layer) is not None or tokens & {"wall","walls","column","columns","door","doors","window","windows","glazing","opening","openings","jamb","jambs"}:
        return False
    if tokens & {"slab","slabs","stormwater","service","services","mechanical","electrical","hydraulic","gas","roof","roofing","ceiling","ceilings"}:
        return True
    return bool(tokens & _NONSTRUCTURAL and not tokens & _PROTECTED)

def blank_named_nonstructural_paths(original, candidates):
    if len(original) != len(candidates):
        raise ValueError("source path identity mismatch")
    result=[];count=0
    for row,candidate in zip(original,candidates):
        layer=row.get("layer") or ""
        tokens=set(layer_words(layer))
        # A source-scoped post classifier may have assigned a protected
        # structural role to an originally anonymous or fixture-named path.
        candidate_tokens=set(layer_words(candidate.get("layer")))
        if (candidate.get("items") and tokens & _NONSTRUCTURAL and not tokens & _PROTECTED
                and not candidate_tokens & _PROTECTED
                and source_wall_layer_role(layer) is None
                and source_wall_layer_role(candidate.get("layer")) is None):
            result.append({"layer":"","fill":None,"color":None,"items":()});count+=1
        else:
            result.append(candidate)
    return tuple(result),count


def anonymous_drafting_path_groups(original, words):
    """Conservative native drafting witnesses; never alter source evidence."""
    from math import isfinite
    from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
    from pb_source_room_trace_acceptance_runtime import recover_native_annotation_leader_paths
    from pb_source_sheet_frame_roles_shadow import source_sheet_frame_nonwall_path_ids

    def eligible(row):
        width = row.get("width")
        return (not str(row.get("layer") or "").strip()
                and row.get("type") == "s" and row.get("fill") is None
                and type(width) in (int, float) and isfinite(width)
                and 0 < width <= .65 and len(row.get("items") or ()) == 1)

    if len(original) > 20_000:
        # The dimension/leader graph remains bounded by its existing cap.
        # Sheet-frame recognition now independently caps the eligible native
        # rule inventory; do not suppress that source-owned exclusion merely
        # because the sheet contains many unrelated drawing paths.
        return {"sheet_frame": source_sheet_frame_nonwall_path_ids(original, words)}
    # Preserve the full path-index universe. Only anonymous thin strokes may
    # participate in either drafting graph; explicit structural paths cannot
    # supply a false tick/arrow witness. Filled and layered ink remains intact.
    graph = tuple(row if eligible(row) else {"items": ()} for row in original)
    return {
        "dimension_ink": recover_ticked_dimension_ink(graph),
        "annotation_leader": recover_native_annotation_leader_paths(graph, words),
        "sheet_frame": source_sheet_frame_nonwall_path_ids(original, words),
    }


def blank_anonymous_drafting_paths(original, candidates, groups):
    """Mask only exact native indices, preserving all other candidate paths."""
    if len(original) != len(candidates):
        return tuple(candidates), {}
    result = list(candidates)
    counts = {}
    for name, ids in groups.items():
        if any(type(i) is not int or i < 0 or i >= len(original) for i in ids):
            raise ValueError("source_native_path_identity_length_mismatch")
        counts[name] = 0
        for i in sorted(ids):
            if result[i].get("items"):
                result[i] = {"layer": "", "fill": None, "color": None, "items": ()}
                counts[name] += 1
    return tuple(result), counts
