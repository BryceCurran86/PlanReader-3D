"""Bind a unique figured width written inside a painted door swing (shadow).

Owner source rule: the door width is the figure drawn in that door's swing.
This module never invents a width, never uses nearest/first/smallest, and
never overwrites an already-bound figured axis. Default-off; not FIRM.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from pb_live_physical_opening_void_composition import (
    LiveCanonicalOpeningObject,
    LivePhysicalOpeningVoidComposition,
)
from pb_opening_kind_authority import SOURCE_QUARTER_SWING_AND_RADIAL_LEAF
from pb_source_quarter_swing_opening_kind_shadow import (
    _SWING_OPENING_BIND_PT,
    _unique_hosted_door_bindings,
    _witnesses,
)


from pb_source_swing_callout_geometry import (
    SwingFiguredWidthCallout, callouts_from_trusted_native_dimensions,
    point_in_painted_swing_sector, _callouts_in_witness,
)


def apply_source_swing_figured_widths(
    composition: LivePhysicalOpeningVoidComposition,
    *,
    drawings_by_page_id: Mapping[str, Sequence[Mapping[str, Any]]],
    dimensions_by_page_id: Mapping[str, Sequence[Any]],
) -> LivePhysicalOpeningVoidComposition:
    """Stamp a unique in-swing figured width onto the hosted door that owns it."""
    if type(composition) is not LivePhysicalOpeningVoidComposition:
        raise TypeError("composition must be LivePhysicalOpeningVoidComposition")

    by_page: dict[str, list[LiveCanonicalOpeningObject]] = {}
    for opening in composition.canonical_openings:
        by_page.setdefault(str(opening.page_id), []).append(opening)

    updated: dict[str, LiveCanonicalOpeningObject] = {}
    for page_id, openings in by_page.items():
        drawings = drawings_by_page_id.get(page_id)
        if not drawings:
            continue
        callouts = callouts_from_trusted_native_dimensions(
            dimensions_by_page_id.get(page_id, ())
        )
        if not callouts:
            continue
        witnesses = _witnesses(drawings)
        bindings = _unique_hosted_door_bindings(openings, witnesses)
        by_opening_id = {item.canonical_opening_id: item for item in openings}
        sole_callout: dict[str, SwingFiguredWidthCallout] = {}
        owners: dict[str, list[str]] = {}
        for opening_id, witness in bindings.items():
            if by_opening_id[opening_id].figured_single_axis_mm is not None:
                continue
            hits = _callouts_in_witness(witness, callouts)
            if len(hits) != 1:
                continue
            sole_callout[opening_id] = hits[0]
            owners.setdefault(hits[0].callout_id, []).append(opening_id)
        for opening_id, callout in sole_callout.items():
            # A figure that sits in two doors' swings is ambiguous: it belongs to neither, whatever the order.
            if len(owners[callout.callout_id]) != 1:
                continue
            opening = by_opening_id[opening_id]
            evidence_ids = tuple(
                dict.fromkeys((*opening.evidence_ids, callout.callout_id))
            )
            updated[opening_id] = replace(
                opening,
                figured_single_axis_mm=float(callout.value_mm),
                figured_area_record_id=callout.callout_id,
                evidence_ids=evidence_ids,
            )

    if not updated:
        return composition
    return replace(
        composition,
        canonical_openings=tuple(
            updated.get(item.canonical_opening_id, item)
            for item in composition.canonical_openings
        ),
    )


__all__ = [
    "SwingFiguredWidthCallout",
    "apply_source_swing_figured_widths",
    "callouts_from_trusted_native_dimensions",
    "point_in_painted_swing_sector",
]
