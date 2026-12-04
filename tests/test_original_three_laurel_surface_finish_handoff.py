"""Original 3Laurel source-registered surface-finish handoff (registry keyed by the immutable source SHA).

Public CI without the private PDF must skip via require_original_3laurel.
This file is intentionally NOT part of exact-source-safety's public pytest set.
"""
from __future__ import annotations

from tools.run_source_closed_project_handoff import (
    _preflight_registered_original_figure_issuers,
    _registered_source_family_handoff,
)
from tests.original_source_3laurel import ORIGINAL_SHA256, require_original_3laurel

PROJECT_ID = "au_qld_3laurel"


def _slot_handoff(pdf, slots, slot, *, source_sha256=ORIGINAL_SHA256):
    registration = {entry.slot: entry for entry in slots}[slot]
    return _registered_source_family_handoff(
        pdf, registration, workspace_id=1, source_sha256=source_sha256, project_id=PROJECT_ID,
    )


def test_original_three_laurel_surface_finish_handoffs_return_twenty_two_firm_items():
    slots = _preflight_registered_original_figure_issuers(ORIGINAL_SHA256)
    assert [entry.slot for entry in slots] == ["floor_finish_area", "wall_finish_area", "ceiling_area"]
    pdf = require_original_3laurel()

    floor = _slot_handoff(pdf, slots, "floor_finish_area")
    wall = _slot_handoff(pdf, slots, "wall_finish_area")
    ceiling = _slot_handoff(pdf, slots, "ceiling_area")
    assert floor is not None and wall is not None and ceiling is not None
    floor_q, floor_sealed, floor_rows = floor
    wall_q, wall_sealed, wall_rows = wall
    ceiling_q, ceiling_sealed, ceiling_rows = ceiling
    assert len(floor_q) == 7 and len(floor_sealed.quantities) == 7 and len(floor_rows) == 7
    assert len(wall_q) == 8 and len(wall_sealed.quantities) == 8 and len(wall_rows) == 8
    assert (
        len(ceiling_q) == 7
        and len(ceiling_sealed.quantities) == 7
        and len(ceiling_rows) == 7
    )
    assert all(q.status == "firm" and not q.abstained for q in floor_q)
    assert all(q.family == "floor_finish_area" for q in floor_q)
    assert all(q.family == "wall_finish_area" for q in wall_q)
    assert all(q.family == "ceiling_lining" for q in ceiling_q)
    assert all(row["quantity_status"] == "To review" for row in floor_rows)
    assert all(row["quantity_status"] == "To review" for row in wall_rows)
    assert all(row["quantity_status"] == "To review" for row in ceiling_rows)
    assert _slot_handoff(pdf, slots, "floor_finish_area", source_sha256="0" * 64) is None
