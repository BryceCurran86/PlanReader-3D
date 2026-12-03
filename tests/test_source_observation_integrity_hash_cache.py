from __future__ import annotations

import hashlib
from dataclasses import replace

import fitz

from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_observation_authority import (
    PRODUCER_INTEGRITY_FAILURE,
    ObservationSelector,
    SourceObservationProducer,
)


def _single_page_pdf() -> bytes:
    doc = fitz.open()
    try:
        page = doc.new_page(width=300.0, height=200.0)
        page.insert_text(fitz.Point(30.0, 60.0), "SOURCE INTEGRITY CACHE")
        return bytes(doc.tobytes(garbage=4, deflate=True))
    finally:
        doc.close()


def test_resolve_reuses_verified_immutable_source_hash_but_detects_replacement(
    monkeypatch,
) -> None:
    payload = _single_page_pdf()
    producer = SourceObservationProducer(
        producer_method="test-source-hash-cache",
        producer_version="1.0.0",
    )
    published = producer.ingest_native_pdf_bytes(
        document_id="doc-source-hash-cache",
        source_bytes=payload,
        source_locator="memory://source-hash-cache.pdf",
        page_ids=("1",),
    )
    observation_id = published.snapshot.observation_ids[0]
    selector = ObservationSelector(
        document_id=published.revision.document_id,
        revision_id=published.revision.revision_id,
        source_sha256=published.revision.source_sha256,
        snapshot_id=published.snapshot.snapshot_id,
        observation_id=observation_id,
    )

    stored = producer._store.source_bytes_by_revision[published.revision.revision_id]
    tampered = stored + b"tampered"
    source_hash_calls = 0
    real_sha256 = hashlib.sha256

    def counting_sha256(data=b"", *args, **kwargs):
        nonlocal source_hash_calls
        if data is stored or data is tampered:
            source_hash_calls += 1
        return real_sha256(data, *args, **kwargs)

    monkeypatch.setattr(
        "pb_source_observation_authority.hashlib.sha256",
        counting_sha256,
    )

    first = producer.authority().resolve(selector)
    second = producer.authority().resolve(selector)
    assert first.status is EvidenceResolutionStatus.CORROBORATED
    assert second.status is EvidenceResolutionStatus.CORROBORATED
    assert source_hash_calls == 0

    producer._store.source_bytes_by_revision[
        published.revision.revision_id
    ] = tampered
    after_replacement = producer.authority().resolve(selector)

    assert source_hash_calls == 1
    assert after_replacement.status is EvidenceResolutionStatus.CONFLICT
    assert after_replacement.reason_codes == (PRODUCER_INTEGRITY_FAILURE,)


def test_snapshot_membership_index_rebuilds_if_store_snapshot_is_replaced() -> None:
    payload = _single_page_pdf()
    producer = SourceObservationProducer(
        producer_method="test-snapshot-membership-index",
        producer_version="1.0.0",
    )
    published = producer.ingest_native_pdf_bytes(
        document_id="doc-snapshot-membership-index",
        source_bytes=payload,
        source_locator="memory://snapshot-membership-index.pdf",
        page_ids=("1",),
    )
    observation_id = published.snapshot.observation_ids[0]
    selector = ObservationSelector(
        document_id=published.revision.document_id,
        revision_id=published.revision.revision_id,
        source_sha256=published.revision.source_sha256,
        snapshot_id=published.snapshot.snapshot_id,
        observation_id=observation_id,
    )

    assert producer.authority().resolve(selector).status is EvidenceResolutionStatus.CORROBORATED

    stored = producer._store.snapshots[published.snapshot.snapshot_id]
    cached = producer._store.snapshot_observation_id_sets[stored.snapshot_id]
    assert cached[0] is stored
    assert observation_id in cached[1]

    replacement = replace(
        stored,
        observation_ids=tuple(
            item for item in stored.observation_ids if item != observation_id
        ),
    )
    producer._store.snapshots[stored.snapshot_id] = replacement

    result = producer.authority().resolve(selector)
    assert result.status is EvidenceResolutionStatus.CONFLICT
    refreshed = producer._store.snapshot_observation_id_sets[stored.snapshot_id]
    assert refreshed[0] is replacement
    assert observation_id not in refreshed[1]


def test_native_ingestion_uses_exact_canonical_ids_and_fingerprints():
    from pb_migration_contracts import stable_contract_id
    from pb_source_observation_authority import _record_payload, _content_sha256
    doc = fitz.open()
    page = doc.new_page()
    page.draw_rect(fitz.Rect(10, 20, 30, 40))
    page.insert_text((20, 60), 'SOURCE 12.5 m²')
    payload = doc.tobytes()
    doc.close()
    producer = SourceObservationProducer(producer_method='live-physical-net-wall', producer_version='test')
    snap = producer.ingest_native_pdf_bytes(document_id='doc', source_bytes=payload, source_locator='memory://doc.pdf')
    for oid in snap.snapshot.observation_ids:
        record = producer._store.observations[(snap.snapshot.snapshot_id, oid)]
        identity = dict(document_id=record.document_id, revision_id=record.revision_id,
                        partition_id=record.source_partition_id, page_id=record.page_id,
                        kind=record.observation_kind, primitive_ref=record.source_primitive_ref,
                        raw_text=record.raw_text, geometry=record.geometry)
        assert oid == stable_contract_id('source_observation', identity, digest_chars=32)
        assert record.observation_payload_sha256 == _content_sha256(_record_payload(record))



def test_native_hash_fragments_preserve_canonical_unicode_and_float_encodings():
    from pb_source_observation_authority import _NativeRecordHasher, _native_payload_sha256
    from pb_migration_contracts import stable_contract_id
    document, revision, digest, method, version = 'doc"\\é', 'revision\n', 'a' * 64, 'method\t', 'version😀'
    hasher = _NativeRecordHasher(document, revision, digest, method, version)
    for page in ('1', '2'):
        for kind in ('native_pdf_word', 'native_pdf_segment', 'native_pdf_rect', 'native_pdf_page'):
            for text, geometry in (('', ()), ('control\n\t"\\m²', (-0.0, 1e-25, 1e100, 12.345)), ('漢字', (1.0, 2.0))):
                partition, primitive = 'page:' + page, 'ref"\\😀'
                oid, fingerprint = hasher.hashes(page, partition, kind, primitive, text, geometry)
                identity = dict(document_id=document, revision_id=revision, partition_id=partition,
                                page_id=page, kind=kind, primitive_ref=primitive, raw_text=text, geometry=geometry)
                assert oid == stable_contract_id('source_observation', identity, digest_chars=32)
                payload = dict(document_id=document, revision_id=revision, source_sha256=digest,
                               source_partition_id=partition, page_id=page, observation_kind=kind,
                               source_primitive_ref=primitive, raw_text=text, geometry=geometry,
                               observation_id=oid, origin_kind='native', derivation_parent_ids=(),
                               producer_method=method, producer_version=version, viewport_id=None)
                assert fingerprint == _native_payload_sha256(payload)
