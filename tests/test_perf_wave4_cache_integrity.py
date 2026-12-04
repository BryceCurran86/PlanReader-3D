"""Negative cross-authority, GC eviction, tamper, and concurrency tests for Wave 4 caches."""
from __future__ import annotations

import gc
import hashlib
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pb_source_ceiling_finish_evidence as ceiling_ev
from pb_migration_contracts import EvidenceResolutionStatus


class _FakeStore:
    def __init__(self, revision_id: str, raw_bytes: bytes, sha256: str) -> None:
        self.source_bytes_by_revision = {revision_id: raw_bytes}
        self._expected_sha = sha256

    def source_bytes_match_revision(self, revision_id: str, data: bytes, expected_sha: str) -> bool:
        return hashlib.sha256(data).hexdigest() == expected_sha


class _FakeAuthority:
    def __init__(self, receipts: dict[tuple[str, str], SimpleNamespace], *, trusted: bool = True) -> None:
        self._receipts = receipts
        self.trusted = trusted
        self.resolve_calls = 0

    def resolve_text(self, selector):
        self.resolve_calls += 1
        receipt = self._receipts.get((selector.snapshot_id, selector.observation_id))
        if receipt is None:
            return SimpleNamespace(
                status=EvidenceResolutionStatus.ABSTAINED,
                trusted_text=None,
                receipt=None,
            )
        if not self.trusted or not getattr(receipt, "trusted", True):
            return SimpleNamespace(
                status=EvidenceResolutionStatus.ABSTAINED,
                trusted_text=None,
                receipt=receipt,
            )
        return SimpleNamespace(
            status=EvidenceResolutionStatus.CORROBORATED,
            trusted_text=receipt.raw_text,
            receipt=receipt,
        )


class _FakeProducer:
    def __init__(self, store: _FakeStore, authority: _FakeAuthority, published: SimpleNamespace) -> None:
        self._producer = SimpleNamespace(_store=store)
        self._authority = authority
        self._published = published

    def published_snapshot_for_revision(self, revision_id: str):
        return self._published if self._published.revision.revision_id == revision_id else None

    def text_integrity_authority(self):
        return self._authority


def _make_published(doc_id: str, rev_id: str, sha: str, snap_id: str, obs_ids: tuple[str, ...]):
    return SimpleNamespace(
        revision=SimpleNamespace(document_id=doc_id, revision_id=rev_id, source_sha256=sha),
        snapshot=SimpleNamespace(snapshot_id=snap_id),
        text_observation_ids=obs_ids,
        coverage=SimpleNamespace(decoded_pages=(1, 2)),
    )


def _receipt(page_id: str, block_no: int, line_no: int, word_no: int, text: str, *, trusted: bool = True):
    return SimpleNamespace(
        page_id=page_id,
        block_no=block_no,
        line_no=line_no,
        word_no=word_no,
        raw_text=text,
        geometry=(10.0, 10.0, 50.0, 20.0),
        trusted=trusted,
    )


def test_cross_producer_isolation_with_identical_ids():
    raw = b"%PDF-1.4\nfake-bytes"
    sha = hashlib.sha256(raw).hexdigest()
    published = _make_published("doc-1", "rev-1", sha, "snap-1", ("obs-1",))

    auth_a = _FakeAuthority({("snap-1", "obs-1"): _receipt("1", 0, 0, 0, "PLASTERBOARD")})
    prod_a = _FakeProducer(_FakeStore("rev-1", raw, sha), auth_a, published)

    auth_b = _FakeAuthority({("snap-1", "obs-1"): _receipt("2", 0, 0, 0, "PLASTERBOARD")})
    prod_b = _FakeProducer(_FakeStore("rev-1", raw, sha), auth_b, published)

    part_a = ceiling_ev._page_observation_ids_for_snapshot(prod_a, auth_a, published)
    part_b = ceiling_ev._page_observation_ids_for_snapshot(prod_b, auth_b, published)

    assert part_a == {"1": ("obs-1",)}
    assert part_b == {"2": ("obs-1",)}
    assert auth_a.resolve_calls == 1
    assert auth_b.resolve_calls == 1


def test_weakkey_eviction_on_producer_garbage_collection():
    raw = b"%PDF-1.4\nevict-test"
    sha = hashlib.sha256(raw).hexdigest()
    published = _make_published("doc-gc", "rev-gc", sha, "snap-gc", ("obs-gc",))

    def _populate() -> None:
        auth = _FakeAuthority({("snap-gc", "obs-gc"): _receipt("1", 0, 0, 0, "GYPROCK")})
        prod = _FakeProducer(_FakeStore("rev-gc", raw, sha), auth, published)
        assert ceiling_ev._page_observation_ids_for_snapshot(prod, auth, published) == {"1": ("obs-gc",)}
        assert prod in ceiling_ev._PAGE_OBS_INDEX_CACHE

    _populate()
    gc.collect()
    # Every collected producer must be automatically evicted from WeakKeyDictionary.
    for cached_prod in list(ceiling_ev._PAGE_OBS_INDEX_CACHE.keys()):
        assert getattr(cached_prod, "_published", None) is not published


def test_tampered_source_bytes_and_mutated_receipt_bypass_cache():
    raw = b"%PDF-1.4\nintact-bytes"
    sha = hashlib.sha256(raw).hexdigest()
    published = _make_published("doc-t", "rev-t", sha, "snap-t", ("obs-1",))

    store = _FakeStore("rev-t", raw, sha)
    auth = _FakeAuthority({("snap-t", "obs-1"): _receipt("1", 0, 0, 0, "PLASTERBOARD")})
    prod = _FakeProducer(store, auth, published)

    # First call populates cache; second call hits cache (no extra resolve_text).
    assert ceiling_ev._page_observation_ids_for_snapshot(prod, auth, published) == {"1": ("obs-1",)}
    assert auth.resolve_calls == 1
    assert ceiling_ev._page_observation_ids_for_snapshot(prod, auth, published) == {"1": ("obs-1",)}
    assert auth.resolve_calls == 1

    # Mutate receipt in place -> fingerprint changes -> cache must rebuild.
    auth._receipts[("snap-t", "obs-1")] = _receipt("2", 0, 0, 0, "PLASTERBOARD")
    assert ceiling_ev._page_observation_ids_for_snapshot(prod, auth, published) == {"2": ("obs-1",)}
    assert auth.resolve_calls == 2

    # Tamper source bytes in store -> integrity check fails -> cache bypassed.
    store.source_bytes_by_revision["rev-t"] = b"%PDF-1.4\ntampered"
    assert ceiling_ev._page_observation_ids_for_snapshot(prod, auth, published) == {"2": ("obs-1",)}
    assert auth.resolve_calls == 3


def test_concurrent_page_partition_cache_access_is_safe():
    raw = b"%PDF-1.4\nconcurrent-bytes"
    sha = hashlib.sha256(raw).hexdigest()
    published = _make_published("doc-c", "rev-c", sha, "snap-c", ("obs-1", "obs-2"))
    auth = _FakeAuthority(
        {
            ("snap-c", "obs-1"): _receipt("1", 0, 0, 0, "PLASTERBOARD"),
            ("snap-c", "obs-2"): _receipt("2", 0, 0, 0, "VILLA"),
        }
    )
    prod = _FakeProducer(_FakeStore("rev-c", raw, sha), auth, published)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda _: ceiling_ev._page_observation_ids_for_snapshot(prod, auth, published),
                range(32),
            )
        )
    assert all(r == {"1": ("obs-1",), "2": ("obs-2",)} for r in results)
