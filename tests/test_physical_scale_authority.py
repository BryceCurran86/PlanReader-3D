from __future__ import annotations

import fitz

from pb_migration_contracts import EvidenceResolutionStatus
from pb_page_scale_calibration_authority import POINTS_PER_METRE_AT_1_1
from pb_physical_scale_authority import PhysicalScaleProducer, PhysicalScaleSelector
from pb_source_visibility_authority import SourceVisibilityProducer


def _near_agreeing_bar_pdf() -> tuple[bytes, float]:
    expected_span = POINTS_PER_METRE_AT_1_1 / 100.0
    measured_span = expected_span * (1.0 + 5.0e-6)
    doc = fitz.open()
    try:
        page = doc.new_page(width=420.0, height=260.0)
        x0 = 60.0
        x1 = x0 + measured_span
        y = 100.0
        shape = page.new_shape()
        shape.draw_line(fitz.Point(x0, y), fitz.Point(x1, y))
        shape.draw_line(fitz.Point(x0, y - 8.0), fitz.Point(x0, y + 8.0))
        shape.draw_line(fitz.Point(x1, y - 8.0), fitz.Point(x1, y + 8.0))
        shape.finish(width=1.0)
        shape.commit()
        page.insert_text(fitz.Point(x0 - 2.0, y + 24.0), "0")
        page.insert_text(fitz.Point(x1 - 4.0, y + 24.0), "1m")
        page.insert_text(fitz.Point(260.0, 60.0), "SCALE 1:100")
        return bytes(doc.tobytes(garbage=4, deflate=True)), measured_span
    finally:
        doc.close()


def test_agreeing_ratio_preserves_native_bar_geometry() -> None:
    payload, measured_span = _near_agreeing_bar_pdf()
    source = SourceVisibilityProducer(
        producer_method="physical-scale-native-geometry-regression",
        producer_version="1.0",
    )
    published = source.ingest_native_pdf_bytes(
        document_id="physical-scale-native-geometry-regression",
        source_bytes=payload,
        source_locator="memory://physical-scale-native-geometry-regression.pdf",
    )
    producer = PhysicalScaleProducer.from_source_visibility_producer(source)
    selector = PhysicalScaleSelector(
        document_id=published.revision.document_id,
        revision_id=published.revision.revision_id,
        source_sha256=published.revision.source_sha256,
        snapshot_id=published.snapshot.snapshot_id,
        page_id="1",
    )

    result = producer.publish_scope(selector)

    assert result.status is EvidenceResolutionStatus.CORROBORATED
    assert result.evidence is not None
    assert abs(result.evidence.source_span_pt - measured_span) <= 5.0e-5
    assert abs(result.evidence.points_per_mm - measured_span / 1000.0) <= 5.0e-8
    assert abs(measured_span - POINTS_PER_METRE_AT_1_1 / 100.0) > 1.0e-4


def test_local_dimension_scale_recovers_incomplete_native_chain(monkeypatch):
    from types import SimpleNamespace as N
    from pb_source_dimension_witness_scale_shadow import FiguredDimensionScaleWitness
    import pb_source_dimension_witness_scale_shadow as witness_module
    from pb_raster_plan_dimension_authority import RasterPlanDimensionProducer
    from pb_physical_scale_authority import verified_local_dimension_scale

    with fitz.open() as pdf:
        pdf.new_page(width=420, height=260)
        payload = pdf.tobytes()
    source = SourceVisibilityProducer(producer_method="local-scale-regression", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="local-scale-regression",
        source_bytes=payload, source_locator="memory://local-scale.pdf")
    producer = PhysicalScaleProducer.from_source_visibility_producer(source)
    selector = PhysicalScaleSelector(published.revision.document_id,
        published.revision.revision_id, published.revision.source_sha256,
        published.snapshot.snapshot_id, "1")
    scope = dict(document_id=selector.document_id, revision_id=selector.revision_id,
        source_sha256=selector.source_sha256, page_id="1", viewport_id="page:1")
    native = FiguredDimensionScaleWitness(witness_id="native:1:0", pdf_span_pts=100.,
        figured_mm=3500., axis="horizontal", **scope)
    monkeypatch.setattr(witness_module, "extract_dimension_witnesses_from_native_components",
        lambda **kwargs: (native,))
    calls = []
    def publish(self, **kwargs):
        calls.append(kwargs)
        return N(status=EvidenceResolutionStatus.CANDIDATE, document_id=selector.document_id,
            revision_id=selector.revision_id, source_sha256=selector.source_sha256,
            page_id="1", snapshot_id="fork-snapshot",
            horizontal=N(orientation="horizontal", span_pt=200., value_mm=7000.,
                overall_dimension_id="h", child_dimension_ids=("h1","h2")),
            vertical=N(orientation="vertical", span_pt=160., value_mm=5600.,
                overall_dimension_id="v", child_dimension_ids=("v1","v2")))
    monkeypatch.setattr(RasterPlanDimensionProducer, "publish", publish)
    result = producer.local_dimension_scale(selector)
    assert len(calls) == 1
    assert verified_local_dimension_scale(result, selector)[0] == 35.
    assert source.published_snapshot_for_revision(selector.revision_id) is published

    # A valid opposing dimension is never discarded simply because raster
    # chains agree with one another.
    from dataclasses import replace
    monkeypatch.setattr(witness_module, "extract_dimension_witnesses_from_native_components",
        lambda **kwargs: (replace(native, figured_mm=4200.),))
    assert producer.local_dimension_scale(selector) is None
    assert len(calls) == 2


def test_local_page_scope_alias_respects_viewport_veto(monkeypatch):
    from dataclasses import replace
    from pb_source_dimension_witness_scale_shadow import FiguredDimensionScaleWitness
    import pb_source_dimension_witness_scale_shadow as witnesses
    from pb_physical_scale_authority import verified_local_dimension_scale

    with fitz.open() as pdf:
        pdf.new_page(width=420, height=260)
        payload = pdf.tobytes()
    source = SourceVisibilityProducer(producer_method="local-page-alias", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="local-page-alias",
        source_bytes=payload, source_locator="memory://local-page-alias.pdf")
    producer = PhysicalScaleProducer.from_source_visibility_producer(source)
    selector = PhysicalScaleSelector(published.revision.document_id,
        published.revision.revision_id, published.revision.source_sha256,
        published.snapshot.snapshot_id, "1", "page:1")

    def extract(**kwargs):
        scope = {key: kwargs[key] for key in ("document_id", "revision_id",
            "source_sha256", "page_id", "viewport_id")}
        return tuple(FiguredDimensionScaleWitness(witness_id=f"dim:{i}:0",
            pdf_span_pts=100., figured_mm=3500., axis=axis, **scope)
            for i, axis in enumerate(("horizontal", "vertical")))
    monkeypatch.setattr(witnesses, "extract_dimension_witnesses_from_native_components", extract)
    result = producer.local_dimension_scale(selector)
    assert verified_local_dimension_scale(result, selector)[0] == 35.
    assert result.viewport_id == "page:1"
    assert producer.local_dimension_scale(replace(selector, viewport_id="foreign:1")) is None

    # A page with independently segmented viewports must not be widened.
    monkeypatch.setattr(producer, "_scope_bbox",
        lambda *args: (None, "physical_scale_viewport_required"))
    assert producer.local_dimension_scale(selector) is None
