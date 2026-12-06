"""Historical #4127: exact original measurement methods at customer projection."""
from types import SimpleNamespace

import pytest

from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_live_floor_area_customer_projection import _measurement_authority


FIGURED = {"figured_dimension_ids": ("horizontal", "vertical")}
SCALED = {"resolved_scale_id": "native-scale", "scale_status": "resolved",
          "scale_conflicts": (), "scale_fingerprint": "native-fingerprint"}


@pytest.mark.parametrize("method,metadata", [
    (MeasurementAuthorityType.DOCUMENTED_DIMENSION.value, FIGURED),
    (MeasurementAuthorityType.PDF_SCALED.value, SCALED),
])
def test_exact_native_method_retained(method, metadata):
    assert _measurement_authority(SimpleNamespace(authority=method, metadata=metadata, quantity_id="q"))


@pytest.mark.parametrize("method", [
    "figured_dimension", " documented_dimension", "documented/figured",
    "imported_figured", "scaled_geometry", "inferred_scale", "geometry",
    "pdf_scaled ", "PDF_SCALED", None, True,
])
def test_alias_cannot_borrow_native_method(method):
    assert _measurement_authority(SimpleNamespace(
        authority=method, metadata={**FIGURED, **SCALED})) is None


@pytest.mark.parametrize("changes", [
    {"scale_conflicts": None}, {"scale_conflicts": ("other-scale",)},
    {"scale_fingerprint": " padded"}, {"scale_fingerprint": 1},
    {"scale_fingerprint": ""},
])
def test_malformed_scale_receipt_rejected(changes):
    assert _measurement_authority(SimpleNamespace(
        authority=MeasurementAuthorityType.PDF_SCALED.value,
        metadata={**SCALED, **changes})) is None


def test_missing_scale_census_rejected():
    metadata = {k:v for k,v in SCALED.items() if k != "scale_conflicts"}
    assert _measurement_authority(SimpleNamespace(
        authority=MeasurementAuthorityType.PDF_SCALED.value, metadata=metadata)) is None
