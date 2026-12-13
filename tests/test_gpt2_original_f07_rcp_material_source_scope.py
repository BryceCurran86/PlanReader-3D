"""Original A120 F07 RCP material producer page-scope integration (private source).

The tests cannot certify original source on public CI without the owner's
SHA-pinned PDF. They do not publish metric areas or customer quantities.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import fitz
import pytest

import pb_source_material_semantic_authority as material
import pb_viewport_segmentation as f07
from pb_source_visibility_authority import SourceVisibilityProducer


ORIGINAL = Path("documents/sources/Arch_Combined_Maryborough_Service_Station.pdf")
SHA = "b1be53531412005f42937c89d0cfce66fbbe608315016bbb56731029ffc9e007"


@pytest.fixture(scope="module")
def source():
    if not ORIGINAL.is_file():
        pytest.skip("PRIVATE ORIGINAL SOURCE UNAVAILABLE: exact F07 material acceptance NOT VERIFIED")
    data=ORIGINAL.read_bytes()
    assert hashlib.sha256(data).hexdigest()==SHA
    with fitz.open(stream=data,filetype="pdf") as doc:
        assert len(doc)==31
        assert doc[8].rotation==90
        selected=f07.segment_page_viewports(
            doc[8], page_number=9,
            source_connected_table_cell_shadow=True,
            source_native_multipath_semantic_frame_shadow=True,
            source_connected_text_cell_plan_frame_shadow=True,
        )
        # The viewport ordinal can change when a previously duplicated title
        # is deduplicated. Preserve the original role, extent and ink proof.
        resolved = [v for v in selected if v.status == f07.ViewportSegmentationStatus.RESOLVED.value]
        plans = [v for v in resolved if v.view_type == "reflected_ceiling_plan"]
        schedules = [v for v in resolved if v.view_type == "schedule"]
        assert len(plans) == len(schedules) == 1
        assert plans[0].bounding_box == pytest.approx((279.84,470.72,1219.44,1926.80),abs=0.02)
        assert schedules[0].bounding_box == pytest.approx((1393.68,416.0,1496.4,991.04),abs=0.02)
        assert f07.validate_non_overlapping_viewports(selected)
        # Positive source view EXTENT only; never a structural wall.
        ink=plans[0].provenance.get(
            "source_connected_text_cell_plan_frame_shadow"
        )
        assert ink is not None
    source=SourceVisibilityProducer(
        producer_method="gpt2-private-F07-rcp-material",
        producer_version="1",
    )
    published=source.ingest_native_pdf_bytes(
        document_id="private-source-test-only",
        source_bytes=data,
        source_locator="memory:original-a120-source",
        page_ids=("9",),
    )
    assert published.revision.source_sha256==SHA
    return source,published


def test_original_page9_rcp_material_factory_consumes_source_owned_plan_scope(source):
    upstream,published=source
    producer=material.SourceMaterialSemanticProducer.for_source_connected_original_rcp_plan_shadow(
        upstream,page_ids=("9",),
    )
    auth=producer.publish(published.revision.revision_id)
    assert auth is not None
    scopes=producer.published_occurrence_results()
    assert isinstance(scopes,tuple)
    assert all(scope.status is not None for scope in scopes)
    assert all(not hasattr(scope,"commercial_projection_allowed") for scope in scopes)
    assert producer._source_connected_rcp_plan_page_ids==frozenset({"9"})
    assert producer._source_native_schedule_page_ids==frozenset({"9"})


def test_original_rcp_material_optin_does_not_change_default_producer_mode(source):
    upstream,published=source
    default=material.SourceMaterialSemanticProducer.from_source_visibility_producer(
        upstream,
    )
    assert default._source_connected_rcp_plan_page_ids==frozenset()
    assert default._source_native_schedule_page_ids==frozenset()
    default.publish(published.revision.revision_id)
    assert default._source_connected_rcp_plan_page_ids==frozenset()


def test_original_incomplete_rcp_retains_individually_proven_finish_lines():
    import os
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    path = Path(os.environ.get("PLANREADER_ORIGINAL_MARYBOROUGH", str(ORIGINAL)))
    if not path.is_file():
        pytest.skip("PRIVATE ORIGINAL SOURCE UNAVAILABLE")
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == SHA
    upstream = SourceVisibilityProducer(
        producer_method="directed-finish-material", producer_version="1.0",
        source_native_finish_text_shadow=True, source_glyph_ledger_text_trust=True,
    )
    published = upstream.ingest_native_pdf_bytes(
        document_id="private-source-test-only", source_bytes=data,
        source_locator="memory:original-a120-source", page_ids=("9",),
    )
    producer = material.SourceMaterialSemanticProducer.for_source_connected_original_rcp_plan_shadow(
        upstream, page_ids=("9",),
    )
    authority = producer.publish(published.revision.revision_id)
    views = [v for v in producer.published_plan_viewports() if v.view_type == "reflected_ceiling_plan"]
    assert len(views) == 1
    lineage = dict(document_id=published.revision.document_id, revision_id=published.revision.revision_id,
        source_sha256=SHA, snapshot_id=published.snapshot.snapshot_id)
    scope = authority.resolve_occurrences(material.SourceMaterialOccurrenceSelector(
        **lineage, page_id="9", viewport_id=views[0].view_id))
    assert scope.status is Status.ABSTAINED
    assert not scope.scope_complete and scope.unresolved_source_text_observation_ids
    assert not scope.source_viewport_ownership_id
    fpb = [r for r in scope.records if r.code == "FPB"]
    assert fpb and len({r.record_id for r in fpb}) == len(fpb)
    definition = authority.resolve_definition(material.SourceMaterialDefinitionSelector(**lineage, code="FPB"))
    assert definition.status is Status.CORROBORATED
    assert all(r.definition_record_id == definition.record.record_id and
        r.source_sha256 == SHA and r.page_id == "9" and
        r.source_text_observation_ids and
        not set(r.source_text_observation_ids).intersection(scope.unresolved_source_text_observation_ids)
        for r in fpb)
    assert not any(r.code in {"D-1", "T-1", "T-2", "B-1", "NPW"} for r in scope.records)
