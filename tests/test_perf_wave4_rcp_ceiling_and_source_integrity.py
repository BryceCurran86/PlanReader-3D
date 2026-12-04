"""Wave 4 parity & integrity tests: O(1) source-bytes verification, RCP viewport cache, and snapshot text indexing."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

from pb_source_ceiling_finish_evidence import (
    _PAGE_OBS_INDEX_CACHE,
    _page_observation_ids_for_snapshot,
)
from pb_source_observation_authority import SourceObservationProducer


def test_source_bytes_match_revision_o1_hit_and_tamper_rejection():
    store = SourceObservationProducer(producer_method="test", producer_version="1.0")._store
    payload = b"%PDF-1.4 synthetic architectural sheet payload" * 100
    digest = hashlib.sha256(payload).hexdigest()
    store.source_bytes_by_revision["rev-1"] = payload

    # First call hashes and caches exact bytes object identity.
    assert store.source_bytes_match_revision("rev-1", payload, digest) is True
    # Second call with exact same immutable bytes hits O(1) verified cache.
    assert store.source_bytes_match_revision("rev-1", payload, digest) is True
    # Swapped/tampered bytes must fail closed even on the same revision_id!
    tampered = b"%PDF-1.4 tampered payload"
    assert store.source_bytes_match_revision("rev-1", tampered, digest) is False


def test_ceiling_finish_snapshot_text_index_caches_across_multi_viewport_calls():
    _PAGE_OBS_INDEX_CACHE.clear()
    resolve_calls = 0

    class _FakeAuthority:
        def __init__(self):
            self._receipts = {
                ("snap-1", "p1_w_0"): SimpleNamespace(page_id="1", block_no=0, line_no=0, word_no=0),
                ("snap-1", "p1_w_1"): SimpleNamespace(page_id="1", block_no=0, line_no=0, word_no=1),
                ("snap-1", "p2_w_0"): SimpleNamespace(page_id="2", block_no=0, line_no=0, word_no=0),
            }

        def resolve_text(self, selector):
            nonlocal resolve_calls
            resolve_calls += 1
            return SimpleNamespace(receipt=self._receipts.get((selector.snapshot_id, selector.observation_id)))

    class _FakeProducer:
        pass

    producer = _FakeProducer()
    authority = _FakeAuthority()
    published = SimpleNamespace(
        revision=SimpleNamespace(document_id="doc-1", revision_id="rev-1", source_sha256="a" * 64),
        snapshot=SimpleNamespace(snapshot_id="snap-1"),
        text_observation_ids=("p1_w_0", "p1_w_1", "p2_w_0"),
    )

    first = _page_observation_ids_for_snapshot(producer, authority, published)
    assert resolve_calls == 3
    assert first == {"1": ("p1_w_0", "p1_w_1"), "2": ("p2_w_0",)}

    # Subsequent viewport queries on the same immutable snapshot incur 0 extra index resolve_text calls.
    second = _page_observation_ids_for_snapshot(producer, authority, published)
    assert resolve_calls == 3
    assert second is first
