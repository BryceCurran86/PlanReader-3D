"""Independent source-integrity regressions for H11-H15."""
from dataclasses import replace
import hashlib

import pytest

from tools import audit_owner_retention_receipts as audit
from tests.test_customer_output_verification import sealed_and_rows
from tests.test_live_opening_external_door_height_estimate_publication import (
    _roles, _bare_external_door, _composition,
)
from pb_live_opening_external_door_height_estimate_publication import (
    apply_live_external_door_height_estimates,
)
from pb_live_floor_area_quantity_publication import publish_live_floor_area_quantities
from tests.test_live_floor_area_quantity_publication_integrity import _claim_with, _source_area
from tests.test_source_outlined_drawing_admission_shadow_v1 import _make_outlined_pdf


def test_retention_rejects_foreign_revision_universe(monkeypatch):
    sealed, rows = sealed_and_rows()
    candidate = replace(sealed, revision_ids=("foreign-revision",))
    # Isolate the comparator guard; the verifier normally rejects tampered seals.
    checked = audit.verify_sealed_customer_output(sealed, rows)
    monkeypatch.setattr(audit, "verify_sealed_customer_output", lambda *args: checked)
    with pytest.raises(ValueError, match="source universe"):
        audit.compare_verified_customer_retention(sealed, rows, candidate, rows)


def test_role_receipt_cannot_be_reused_across_pages():
    roles = _roles("wall-1")
    foreign = replace(roles.traces[0], page_id="4", physical_wall_id="other-wall")
    original = _bare_external_door()
    result = apply_live_external_door_height_estimates(
        composition=_composition(original),
        whole_wall_role_composition=replace(roles, traces=roles.traces + (foreign,)),
    )
    assert result.canonical_openings == (original,)


@pytest.mark.parametrize("description", ["Timber door 2100 high", "Height: 2.4 m", "Door 2400 mm height"])
def test_explicit_height_description_prevents_default(description):
    original = _bare_external_door(schedule_row_description=description)
    result = apply_live_external_door_height_estimates(
        composition=_composition(original), whole_wall_role_composition=_roles("wall-1"),
    )
    assert result.canonical_openings == (original,)


@pytest.mark.parametrize("viewport", [None, "", " vp-1 ", "other-vp"])
def test_floor_requires_exact_source_viewport(viewport):
    claim = _claim_with(_source_area())
    assert len(publish_live_floor_area_quantities(claim)) == 1
    floor = replace(claim.canonical_floors[0], viewport_id=viewport)
    assert publish_live_floor_area_quantities(replace(claim, canonical_floors=(floor,))) == ()


def test_outlined_admission_snapshots_mutable_source(monkeypatch):
    import pb_source_outlined_drawing_admission_shadow as admission
    from pb_source_outlined_vector_font_shadow import admit_and_extract_outlined_drawing_set_shadow
    raw = bytearray(_make_outlined_pdf(border_titles=("GROUND FLOOR PLAN",)))
    digest = hashlib.sha256(raw).hexdigest()
    original = admission.evaluate_outlined_drawing_admission_shadow

    def mutate_after_admission(data, **kwargs):
        result = original(data, **kwargs)
        raw[:] = b"changed after admission"
        assert isinstance(data, bytes)
        return result

    monkeypatch.setattr(admission, "evaluate_outlined_drawing_admission_shadow", mutate_after_admission)
    result = admit_and_extract_outlined_drawing_set_shadow(
        raw, expected_source_sha256=digest, ocr_callable=lambda _: (),
    )
    assert result.source_sha256 == digest
    assert result.selected_page_indices == (0,)
    assert result.ocr_witness_bundle is not None
