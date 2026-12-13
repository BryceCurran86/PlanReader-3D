"""Lane A: independently bounded irregular finish admission (unexecuted)."""
from dataclasses import replace

from pb_authenticated_section_metric import SectionMetric
from pb_geometry_takeoff_model import MeasurementAuthorityType
import pb_live_section_customer_output as module
from test_commercial_section_quantity import parent, binding
from test_section_source_closed_export import seal
from types import SimpleNamespace as NS


def test_irregular_finish_section_admission_preserves_existing_ownership(monkeypatch):
    p = parent()
    p = replace(p, authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
                metadata={**p.metadata, "figured_dimension_ids": ("dim1", "dim2")})
    # L-shaped finish: its enclosing bounds overlap the existing rectangle,
    # but the rectangle lies wholly in the missing quadrant of the L.
    b = replace(binding(), metric=SectionMetric("a", ("boundary-a",),
        ((0, 0), (6, 0), (6, 2), (2, 2), (2, 6), (0, 6))))
    result = seal(monkeypatch, (b,), p=p)
    monkeypatch.setattr(module, "seal_live_floor_sections", lambda **kw: result)
    claim = NS(section_source_runtime=object(),
               canonical_floors=(NS(canonical_floor_id="floor"),), canonical_ceilings=())
    run, rows, diagnostics = module.project_live_section_customer_output(
        claim=claim, workspace_id=1, project_id="test")
    assert run is not None and len(rows) == 1 and not diagnostics
    old = dict(rows[0], quantity_id="other", source_bbox=[3, 3, 5, 5],
               canonical_entity_ids=[], commercial_projection_provenance={})
    assert module.admit_nonoverlapping_section_rows(run, rows, (old,)) == rows
    overlap = dict(old, source_bbox=[1, 1, 3, 3])
    assert module.admit_nonoverlapping_section_rows(run, rows, (overlap,)) == ()
    missing = dict(old, source_bbox=None)
    assert module.admit_nonoverlapping_section_rows(run, rows, (missing,)) == ()
    assert module.admit_nonoverlapping_section_rows(run, rows, rows) == ()
