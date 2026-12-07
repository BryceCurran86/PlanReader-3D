"""Owner-only original-source production regression, not a benchmark scorer.

The document remains on the owner's machine. Unlike the narrow correspondence
fixture, this exercises the actual extraction, surface claim, seal and customer
projection without substituting a canonical room or wall.
"""
import os
from pathlib import Path

import pytest


def test_office_production_floor_finish_customer_path():
    if os.environ.get("PLANREADER_OWNER_PRODUCTION_REPLAY") != "1":
        pytest.skip("explicit owner original-source production replay required")
    source = os.environ.get("PLANREADER_ORIGINAL_MARYBOROUGH")
    if not source or not Path(source).is_file():
        pytest.fail("owner replay requested without original PDF")
    from pb_live_physical_net_wall_integration import collect_live_physical_net_wall_claim
    from pb_live_floor_finish_area_source_closed_export import seal_live_floor_finish_area_run
    from pb_live_floor_finish_customer_projection import project_live_floor_finish_customer_rows
    from pb_customer_output_verification import verify_sealed_customer_output

    # Page numbers are fixture inputs only; no source selection or expected
    # area is introduced into production algorithms.
    claim = collect_live_physical_net_wall_claim(
        Path(source), pages=(6, 8, 10, 15), topology_pages=(6,),
        room_area_support_pages=(8, 10), surface_semantic_pages=(6, 8, 10, 15),
        source_native_finish_text_shadow=True,
    )
    diagnostics = claim.surface_pipeline_diagnostics
    assert len(claim.floor_finish_scope_recoveries) >= 1, diagnostics
    rows = project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="owner_original")
    sealed = seal_live_floor_finish_area_run(
        claim, workspace_id=1, project_id="owner_original")
    verify_sealed_customer_output(sealed, rows)
    office = [row for row in rows if row["location"].strip().casefold() == "office"]
    assert len(office) == 1, diagnostics
    assert office[0]["quantity"] == pytest.approx(9.05352, abs=1e-9)
    assert office[0]["unit"] == "m2"

    # Check the independently sourced RCP output from the same production claim.
    from pb_live_ceiling_customer_projection import project_live_ceiling_customer_rows
    from pb_live_ceiling_lining_source_closed_export import seal_live_ceiling_lining_run
    ceiling_rows = project_live_ceiling_customer_rows(claim, workspace_id=1, project_id="owner_original")
    ceiling_sealed = seal_live_ceiling_lining_run(claim, workspace_id=1, project_id="owner_original")
    verify_sealed_customer_output(ceiling_sealed, ceiling_rows)
    office_ceilings = [r for r in ceiling_rows if r["location"].strip().casefold() == "office"]
    assert len(office_ceilings) == 1, diagnostics
    assert office_ceilings[0]["quantity"] == pytest.approx(9.05352, abs=1e-9)
    assert office_ceilings[0]["unit"] == "m2"
    assert "GRID" in office_ceilings[0]["element"]
