"""Source-owned nonstructural groups for wall topology, never quantity deletion."""
from pb_source_fixture_layer_scope import explicit_equipment_layer
from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
from pb_source_room_trace_acceptance_runtime import recover_native_annotation_leader_paths

def anonymous_fixture_path_ids(drawings, words):
    """Unique legend-owned nested fixture outlines; no proximity-only masking."""
    import re
    from shapely.geometry import box, LineString
    from shapely.strtree import STRtree
    from pb_source_site_element_witness import legend_definitions, _legend_block_ids
    from pb_source_room_trace_acceptance_runtime import recover_nested_mechanical_frame_paths
    defs = legend_definitions(words)
    codes = {k for k, values in defs.items()
             if len(set(values)) == 1
             and re.search(r"\b(?:REGISTER|GRILLE|DIFFUSER|EXHAUST HOOD|HAND BASIN|SINK|DISHWASHER|BUCKET TRAP|TUNDISH)\b", values[0].upper())
             and not re.search(r"\b(?:WALL|COLUMN|PARTITION|STRUCTURAL|DOOR|WINDOW)\b", values[0].upper())}
    if not codes:
        return frozenset()
    legend_blocks = _legend_block_ids(words)
    labels = [box(*w[:4]) for w in words if len(w)>=7 and w[4] in codes and w[5] not in legend_blocks]
    if not labels:
        return frozenset()
    strokes = []
    for i, row in enumerate(drawings):
        items = row.get("items") or ()
        if (str(row.get("layer") or "").strip() or row.get("type") != "s"
            or row.get("fill") is not None or row.get("color") != (0.,0.,0.)
            or not 0 < (row.get("width") or 0) <= .65
            or len(items)!=1 or items[0][0]!="l"):
            continue
        line = LineString([tuple(items[0][1]),tuple(items[0][2])])
        if .3 < line.length <= 240:
            strokes.append((i,line))
    if not strokes:
        return frozenset()
    tree = STRtree([line for _,line in strokes])
    owned = set()
    for label in labels:
        window = label.buffer(160)
        local = [strokes[int(j)] for j in tree.query(window)
                 if window.covers(strokes[int(j)][1])]
        # Bound combinatorial work; ambiguous crowded neighborhoods abstain.
        if len(local)>800:
            continue
        result = recover_nested_mechanical_frame_paths(local,label)
        if result is None:
            continue
        face, ids = result
        if sum(face.covers(other) for other in labels)!=1:
            continue
        owned.update(ids)
    return frozenset(owned)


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
        "anonymous_fixture": anonymous_fixture_path_ids(drawings, words),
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
