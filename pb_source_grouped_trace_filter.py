"""Source-owned nonstructural groups for wall topology, never quantity deletion.

CUR-B01: color, generic hatch layers and repetition are hints, not source
ownership. Only independently owned fixture/equipment paths can corroborate
these hints; ambiguous geometry stays in the original wall/opening mask.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Mapping, Sequence

from pb_source_fixture_layer_scope import explicit_equipment_layer
from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
from pb_source_room_trace_acceptance_runtime import recover_native_annotation_leader_paths
from pb_wall_layer_evidence_shadow import is_explicit_wall_layer_name

# Dense short strokes that repeat as a hatch family — never a unique wall return.
_HATCH_REPEAT_MIN = 8
_HATCH_MAX_LENGTH_PT = 28.0
_HATCH_MAX_WIDTH_PT = 0.65

_HATCH_LAYER_TOKENS = frozenset({
    "hatch", "hatches", "hatching", "pattern", "patterns", "poche", "poché",
    "fillpattern", "hatchpattern",
})
_RCP_EQUIPMENT_LAYER_TOKENS = frozenset({
    "downlight", "troffer", "luminaire",
    "grille", "diffuser", "sprinkler", "smoke",
})
_OPENING_LAYER_TOKENS = frozenset({
    "door", "doors", "window", "windows", "opening", "openings", "jamb",
    "frame", "glazing", "storefront", "shopfront",
})
_STRUCTURAL_LAYER_TOKENS = frozenset({
    "structural", "bearing", "column", "columns", "pier", "core",
})

# Live blank allowlist: proven drafting ownership only.
_LIVE_BLANK_GROUP_ALLOWLIST = frozenset({
    "equipment_layer",
    "dimension_ink",
    "annotation_leader",
    "sheet_rules",
})
# Uncorroborated diagnostic hints — never live-blanked by themselves.
_REVIEW_ONLY_GROUP_NAMES = frozenset({
    "owner_excluded_green_ink",
    "explicit_hatch_layer",
    "repeated_hatch_motif",
    "rcp_equipment_layer",
})


def _layer_tokens(layer: Any) -> set[str]:
    if not isinstance(layer, str):
        return set()
    return set(re.findall(r"[a-z0-9]+", layer.lower()))


def _is_protected_structural_or_opening_layer(layer: Any) -> bool:
    if not isinstance(layer, str) or not layer.strip():
        return False
    if is_explicit_wall_layer_name(layer):
        return True
    tokens = _layer_tokens(layer)
    return bool(tokens & (_OPENING_LAYER_TOKENS | _STRUCTURAL_LAYER_TOKENS))


def _owner_excluded_green_ink(color: Any) -> bool:
    """Owner: green aisle/equipment/cold-room details are NOT wall geometry."""
    return (
        isinstance(color, (tuple, list))
        and len(color) == 3
        and all(
            type(component) in (int, float)
            and math.isfinite(float(component))
            and 0 <= float(component) <= 1
            for component in color
        )
        and float(color[1]) >= 0.16
        and float(color[1]) > 1.25 * float(color[0])
        and float(color[1]) > 1.08 * float(color[2])
    )


def _stroke_length(row: Mapping[str, Any]) -> float | None:
    items = row.get("items") or ()
    if len(items) != 1:
        return None
    item = items[0]
    if not isinstance(item, Sequence) or len(item) < 3:
        return None
    try:
        a, b = item[1], item[2]
        x0, y0 = float(a[0] if not hasattr(a, "x") else a.x), float(a[1] if not hasattr(a, "y") else a.y)
        x1, y1 = float(b[0] if not hasattr(b, "x") else b.x), float(b[1] if not hasattr(b, "y") else b.y)
    except Exception:
        return None
    return math.hypot(x1 - x0, y1 - y0)


def _stroke_angle_deg(row: Mapping[str, Any]) -> float | None:
    items = row.get("items") or ()
    if len(items) != 1:
        return None
    item = items[0]
    if not isinstance(item, Sequence) or len(item) < 3:
        return None
    try:
        a, b = item[1], item[2]
        x0, y0 = float(a[0] if not hasattr(a, "x") else a.x), float(a[1] if not hasattr(a, "y") else a.y)
        x1, y1 = float(b[0] if not hasattr(b, "x") else b.x), float(b[1] if not hasattr(b, "y") else b.y)
    except Exception:
        return None
    return math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180.0


def _eligible_anonymous_stroke(row: Mapping[str, Any]) -> bool:
    return (
        not str(row.get("layer") or "").strip()
        and row.get("type") == "s"
        and row.get("fill") is None
        and 0 < float(row.get("width") or 0) <= _HATCH_MAX_WIDTH_PT
        and len(row.get("items") or ()) == 1
    )


def recover_owner_excluded_green_ink_paths(drawings: Sequence[Mapping[str, Any]]) -> frozenset[int]:
    """Color-only candidates; independent native ownership is still required."""
    out: set[int] = set()
    for i, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not row.get("items"):
            continue
        if _is_protected_structural_or_opening_layer(row.get("layer")):
            continue
        if _owner_excluded_green_ink(row.get("color")) or _owner_excluded_green_ink(row.get("fill")):
            out.add(i)
    return frozenset(out)


def recover_explicit_hatch_layer_paths(drawings: Sequence[Mapping[str, Any]]) -> frozenset[int]:
    """Named hatch/pattern hints, not independent proof of nonstructure."""
    out: set[int] = set()
    for i, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not row.get("items"):
            continue
        layer = row.get("layer")
        if _is_protected_structural_or_opening_layer(layer):
            continue
        tokens = _layer_tokens(layer)
        if tokens & _HATCH_LAYER_TOKENS:
            out.add(i)
    return frozenset(out)


def recover_rcp_equipment_layer_paths(drawings: Sequence[Mapping[str, Any]]) -> frozenset[int]:
    """Equipment-specific RCP layers (never generic 'ceiling' alone)."""
    out: set[int] = set()
    for i, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not row.get("items"):
            continue
        layer = row.get("layer")
        if _is_protected_structural_or_opening_layer(layer):
            continue
        if is_explicit_wall_layer_name(layer if isinstance(layer, str) else ""):
            continue
        tokens = _layer_tokens(layer)
        if tokens & _RCP_EQUIPMENT_LAYER_TOKENS and not (tokens & {"wall", "walls"}):
            out.add(i)
    return frozenset(out)


def recover_repeated_hatch_motif_paths(drawings: Sequence[Mapping[str, Any]]) -> frozenset[int]:
    """Local repeated short-stroke families (uncorroborated until intersected)."""
    candidates = defaultdict(list)
    for i, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not _eligible_anonymous_stroke(row):
            continue
        if _is_protected_structural_or_opening_layer(row.get("layer")):
            continue
        length = _stroke_length(row)
        angle = _stroke_angle_deg(row)
        if length is None or angle is None or length <= 0 or length > _HATCH_MAX_LENGTH_PT:
            continue
        signature = (
            round(float(row.get("width") or 0.0), 2),
            round(length, 2),
            round(angle, 1),
        )
        a, b = row["items"][0][1:3]

        def xy(p):
            return (float(p.x), float(p.y)) if hasattr(p, "x") else (float(p[0]), float(p[1]))

        x0, y0 = xy(a)
        x1, y1 = xy(b)
        candidates[signature].append((i, (x0 + x1) / 2, (y0 + y1) / 2))
    result = set()
    cell = 8.0
    for rows in candidates.values():
        if len(rows) < _HATCH_REPEAT_MIN:
            continue
        buckets = defaultdict(list)
        for i, x, y in rows:
            buckets[(math.floor(x / cell), math.floor(y / cell))].append((i, x, y))
        for i, x, y in rows:
            bx, by = math.floor(x / cell), math.floor(y / cell)
            count = 0
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    count += sum(
                        math.hypot(x - u, y - v) <= cell
                        for _, u, v in buckets.get((bx + dx, by + dy), ())
                    )
            if count >= _HATCH_REPEAT_MIN:
                result.add(i)
    return frozenset(result)


def recover_authenticated_legend_fixture_paths(
    drawings: Sequence[Mapping[str, Any]],
    words: Sequence[Any],
    legend_lines: Sequence[str],
) -> frozenset[int]:
    """Legend-owned fixture outline strokes (same proof as blank_legend_fixture_paths)."""
    if not drawings or not legend_lines:
        return frozenset()
    try:
        from pb_source_room_trace_acceptance_runtime import (
            classify_architectural_symbol_holes,
        )
        from pb_source_layer_roles import source_wall_layer_role
    except Exception:
        return frozenset()
    try:
        receipts = classify_architectural_symbol_holes(
            (), drawings, words, legend_lines, discover_fixture_masks=True,
        )
    except Exception:
        return frozenset()
    ids: set[int] = set()
    for receipt in receipts or ():
        if not isinstance(receipt, Mapping):
            continue
        if receipt.get("classification") != "nonstructural_fixture":
            continue
        owners = receipt.get("source_path_ids") or ()
        # A mixed fixture/structural group is ambiguous as a whole.
        if not owners or any(
            type(i) is not int or not (0 <= i < len(drawings))
            or source_wall_layer_role(drawings[i].get("layer")) is not None
            or _is_protected_structural_or_opening_layer(drawings[i].get("layer"))
            for i in owners
        ):
            continue
        for i in owners:
            if type(i) is not int or not (0 <= i < len(drawings)):
                continue
            row = drawings[i]
            if row.get("fill") is None and row.get("items"):
                if not _is_protected_structural_or_opening_layer(row.get("layer")):
                    ids.add(i)
    return frozenset(ids)


def authenticated_live_nonstructural_path_ids(
    drawings: Sequence[Mapping[str, Any]],
    words: Sequence[Any] = (),
    legend_lines: Sequence[str] = (),
    *,
    fixture_path_ids: Sequence[int] | None = None,
    review_hints: Mapping[str, frozenset[int]] | None = None,
) -> dict[str, frozenset[int]]:
    """Review-only subsets of independently owned original nonstructural paths."""
    # Reuse exact native fixture path IDs already emitted by the canonical
    # fixture mask rather than recomputing source geometry during preview.
    if fixture_path_ids is None:
        legend = recover_authenticated_legend_fixture_paths(drawings, words, legend_lines)
    else:
        legend = frozenset(i for i in fixture_path_ids
                           if type(i) is int and 0 <= i < len(drawings)
                           and not _is_protected_structural_or_opening_layer(drawings[i].get("layer"))
                           and drawings[i].get("fill") is None and drawings[i].get("items"))
    equipment = frozenset(i for i, row in enumerate(drawings)
                          if explicit_equipment_layer(row)
                          and not _is_protected_structural_or_opening_layer(row.get("layer")))
    # One hint cannot authenticate another (e.g. green plus repeated strokes).
    owned = legend | equipment
    hints = grouped_nonstructural_review_path_ids(drawings) if review_hints is None else review_hints
    green = hints["owner_excluded_green_ink"] & owned
    hatch_layer = hints["explicit_hatch_layer"] & owned
    rcp = hints["rcp_equipment_layer"] & owned
    motif = hints["repeated_hatch_motif"]
    corroborated_motif = motif & owned
    return {
        "authenticated_legend_fixture": legend,
        "authenticated_owner_green_ink": green,
        "authenticated_hatch_layer": hatch_layer,
        "authenticated_rcp_equipment": rcp,
        "authenticated_corroborated_hatch_motif": corroborated_motif,
    }


def grouped_nonstructural_path_ids(drawings, words, legend_lines=()):
    # Anonymous drafting recovery uses the complete original stroke graph;
    # mixed/explicit structural layers are never eligible for this exclusion.
    def eligible(i):
        row = drawings[i]
        if _is_protected_structural_or_opening_layer(row.get("layer")):
            return False
        return (
            not str(row.get("layer") or "").strip()
            and row.get("type") == "s" and row.get("fill") is None
            and 0 < (row.get("width") or 0) <= .65
            and len(row.get("items") or ()) == 1
        )
    groups = {
        "equipment_layer": frozenset(
            i for i, r in enumerate(drawings) if explicit_equipment_layer(r)
        ),
        "dimension_ink": frozenset(
            i for i in recover_ticked_dimension_ink(drawings) if eligible(i)
        ),
        "annotation_leader": frozenset(
            i for i in recover_native_annotation_leader_paths(drawings, words) if eligible(i)
        ),
    }
    # The canonical fixture stage already consumes original legend ownership.
    # Do not widen the proven mask with diagnostic hint subsets.
    return groups


def grouped_nonstructural_review_path_ids(drawings):
    """Untrusted diagnostic hints (full sets before authentication filter)."""
    return {
        "owner_excluded_green_ink": recover_owner_excluded_green_ink_paths(drawings),
        "explicit_hatch_layer": recover_explicit_hatch_layer_paths(drawings),
        "repeated_hatch_motif": recover_repeated_hatch_motif_paths(drawings),
        "rcp_equipment_layer": recover_rcp_equipment_layer_paths(drawings),
    }


def grouped_nonstructural_review_census(
    drawings: Sequence[Mapping[str, Any]],
    *,
    words: Sequence[Any] = (),
    legend_lines: Sequence[str] = (),
    fixture_path_ids: Sequence[int] | None = None,
    page_index: int | None = None,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """CUR-B01 census: review hints vs authenticated live blank sets."""
    hints = grouped_nonstructural_review_path_ids(drawings)
    auth = authenticated_live_nonstructural_path_ids(
        drawings, words, legend_lines, fixture_path_ids=fixture_path_ids,
        review_hints=hints,
    )
    hint_counts = {name: len(ids) for name, ids in hints.items()}
    auth_counts = {name: len(ids) for name, ids in auth.items()}
    uncorroborated_motif = len(
        hints["repeated_hatch_motif"] - auth["authenticated_corroborated_hatch_motif"]
    )
    return {
        "lane": "cursor_cur_b01_nonstructural_review_census",
        "status": "CANDIDATE" if (sum(hint_counts.values()) or sum(auth_counts.values())) else "ABSTAINED",
        "reason": "independently_owned_subsets_and_review_hints",
        "counts": hint_counts,
        "authenticated_live_counts": auth_counts,
        "uncorroborated_hatch_motif_retained": uncorroborated_motif,
        "path_index_universe_length": len(drawings),
        "applies_to_live_wall_mask": False,  # diagnostic subsets of existing owned paths
        "review_hints_apply_to_live_wall_mask": False,
        "wall_authority": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "mutates_canonical_walls_openings_rooms": False,
        "prediction_input": False,
        "page_index": page_index,
        "source_sha256": source_sha256,
    }


def apply_grouped_trace_filter(candidates, groups):
    """Blank only allowlisted live groups. Review-only keys are ignored."""
    blank = {"layer": "", "fill": None, "color": None, "items": ()}
    out = list(candidates)
    counts = {}
    for name, ids in groups.items():
        counts[name] = 0
        if name not in _LIVE_BLANK_GROUP_ALLOWLIST:
            continue
        for i in sorted(ids):
            if not 0 <= i < len(out):
                raise ValueError("source_native_path_identity_length_mismatch")
            if _is_protected_structural_or_opening_layer(out[i].get("layer")):
                continue
            if out[i].get("items"):
                counts[name] += 1
                out[i] = blank
    return tuple(out), counts


def blank_grouped_nonstructural_paths(
    original, strict, expanded, words, legend_lines=(),
):
    """Apply authenticated nonstructural blanking to both offset-preserving masks.

    Uncorroborated hatch/color review hints are never merged into live blanking.
    """
    if len(original) != len(strict) or len(original) != len(expanded):
        return tuple(strict), tuple(expanded), {}
    from pb_source_sheet_frame_roles_shadow import source_sheet_frame_nonwall_path_ids
    groups = dict(
        grouped_nonstructural_path_ids(original, words, legend_lines=legend_lines)
    )
    groups["sheet_rules"] = source_sheet_frame_nonwall_path_ids(original, words)
    for name in _REVIEW_ONLY_GROUP_NAMES:
        groups.pop(name, None)
    strict, _ = apply_grouped_trace_filter(strict, groups)
    expanded, counts = apply_grouped_trace_filter(expanded, groups)
    return strict, expanded, counts
