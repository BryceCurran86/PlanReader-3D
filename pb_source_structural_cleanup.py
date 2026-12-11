"""Source-index-preserving exclusion of explicitly nonstructural CAD layers."""
import re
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
        tokens=set(re.findall(r"[a-z]+",str(layer).lower()))
        if (candidate.get("items") and tokens & _NONSTRUCTURAL and not tokens & _PROTECTED
                and source_wall_layer_role(layer) is None):
            result.append({"layer":"","fill":None,"color":None,"items":()});count+=1
        else:
            result.append(candidate)
    return tuple(result),count
