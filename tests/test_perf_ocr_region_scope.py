"""Regional OCR does not expand an empty request to the complete page."""
import pytest
from PIL import Image

from pb_portable_raster_ocr_authority import (
    MockOCRBackend, OCRLine, PortableRasterOCRProducer,
    PortableRasterOCRSelector, OCR_SCOPE_UNAVAILABLE,
)
from pb_migration_contracts import EvidenceResolutionStatus


@pytest.mark.parametrize("region", [
    (101., 10., 120., 20.), (-30., 5., -10., 15.),
    (10., 101., 20., 120.), (5., -20., 15., -10.),
])
def test_outside_region_never_calls_ocr(region):
    calls = []
    backend = MockOCRBackend(responder=lambda image, dpi: calls.append(image.size) or ())
    producer = PortableRasterOCRProducer.from_backend_for_tests(
        backend, {"1": Image.new("RGB", (100,100))}, default_dpi=72)
    selector = PortableRasterOCRSelector("doc", "rev", "a"*64, "snap", "1",
                                        target_region_pt=region)
    result = producer.publish(selector)
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    assert OCR_SCOPE_UNAVAILABLE in result.reason_codes
    assert calls == []


def test_valid_region_uses_only_requested_pixels():
    calls = []
    def read(image, dpi):
        calls.append(image.size)
        return (OCRLine("WALL", .95, (0.,0.,5.,5.), (0.,0.,5.,5.)),)
    producer = PortableRasterOCRProducer.from_backend_for_tests(
        MockOCRBackend(responder=read), {"1": Image.new("RGB", (100,100))}, default_dpi=72)
    result = producer.publish(PortableRasterOCRSelector(
        "doc", "rev", "a"*64, "snap", "1", target_region_pt=(10.,20.,30.,40.)))
    assert calls == [(20,20)]
    assert result.record.lines[0].bbox_pt == (10.,20.,15.,25.)
