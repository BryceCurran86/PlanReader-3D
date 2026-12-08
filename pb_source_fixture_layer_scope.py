"""Shared, conservative source-layer exclusion for wall topology only."""
import re
from typing import Mapping, Any

from pb_wall_layer_evidence_shadow import is_explicit_wall_layer_name


def explicit_equipment_layer(row: Mapping[str, Any]) -> bool:
    layer = row.get("layer")
    if not isinstance(layer, str) or is_explicit_wall_layer_name(layer):
        return False
    tokens = set(re.findall(r"[a-z0-9]+", layer.lower()))
    # Mixed structural/opening labels are ambiguous, never negative proof.
    if tokens & {"structural", "bearing", "column", "door", "window", "jamb", "opening", "frame", "glazing"}:
        return False
    return bool(tokens & {"equipment", "furniture", "furnishings", "furn", "eqpm"})
