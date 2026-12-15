from dataclasses import dataclass
from types import SimpleNamespace as NS
from pb_live_external_glazing_review import apply_live_external_glazing_review
from pb_source_external_glazing_reconciliation_shadow import (
    GlazingLineageRef, PhysicalGlazingApertureWitness, GlazingScheduleRowWitness,
    GlazingElevationWitness,
)

@dataclass(frozen=True)
class Opening:
    physical_opening_id: str = "o"
    opening_kind: str = "window"
    revision_id: str = "r"
    document_id: str = "d"
    source_sha256: str = "a"*64
    page_id: str = "1"
    host_wall_id: str = "w"
    wall_local_frame_id: str = "f"
    host_frame_record_id: str = "hf"
    scale_record_id: str = "sc"
    area_m2: float = 3.0
    external_glazing_review: object = None

@dataclass(frozen=True)
class Composition:
    revision_id: str
    canonical_openings: tuple
    glazing_review_inputs: tuple

def test_live_glazing_review_is_exterior_owned_and_does_not_change_area(monkeypatch):
    import pb_live_opening_external_door_height_estimate_publication as role_module
    opening = Opening()
    lineage = GlazingLineageRef("d", "r", "a"*64, "1", "page:1")
    aperture = PhysicalGlazingApertureWitness("o", lineage, "w", 100., 10., "W1", False)
    row = GlazingScheduleRowWitness("s", lineage, "W1", 1000., 2000.)
    elev = GlazingElevationWitness("e", lineage, "W1", "o", 1000., 2000.)
    composition = Composition("r", (opening,), ((aperture, (row,), (elev,), "hf", "sc"),))
    monkeypatch.setattr(role_module, "_external_wall_role_record_ids",
                        lambda roles: ({("1", "w"): "role"}, frozenset()))
    result = apply_live_external_glazing_review(composition, NS(revision_id="r"))
    reviewed = result.canonical_openings[0]
    assert reviewed.area_m2 == opening.area_m2
    assert reviewed.external_glazing_review["reconciled"]
    assert reviewed.external_glazing_review["three_way_evidence_available"]
    assert not reviewed.external_glazing_review["commercial_authority_granted"]
    monkeypatch.setattr(role_module, "_external_wall_role_record_ids",
                        lambda roles: ({}, frozenset()))
    assert apply_live_external_glazing_review(composition, NS(revision_id="r")).canonical_openings == (opening,)
