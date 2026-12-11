"""Tests for PR G: H17-H19 and H21-H24 performance caching, OCR fingerprint, memory release, and batch resume."""
from __future__ import annotations

from pathlib import Path

import pytest

from pb_batch_checkpoint_recovery import (
    BatchWorkItem,
    run_resumable_batch,
)
from pb_shared_pdf_geometry_cache import (
    GeometryCacheKey,
    SharedPdfGeometryCache,
)
from tools import audit_no_job_specific_shared_rules as shared_audit

SHA_A = "1" * 64
SHA_B = "2" * 64


def test_shared_cache_single_extraction_ocr_fingerprint_and_lru_memory_bounds(tmp_path):
    cache = SharedPdfGeometryCache(max_entries=4, max_bytes=4096)
    calls = {"count": 0}

    def extract():
        calls["count"] += 1
        return {"walls": [1, 2, 3], "source": "canonical"}

    k1 = GeometryCacheKey(SHA_A, 0, "rev-1", "rapidocr-v6-sha1", "canonical_trace")
    # Measurement consumer extracts once; VR consumer hits cache (zero duplicate extraction!)
    v1 = cache.get_or_compute(k1, extract)
    v2 = cache.get_or_compute(k1, extract)
    assert v1 == v2
    assert calls["count"] == 1
    assert cache.stats().hits == 1

    # Changing OCR model fingerprint misses immediately (H19)
    k1_new_ocr = GeometryCacheKey(SHA_A, 0, "rev-1", "rapidocr-v7-sha2", "canonical_trace")
    assert cache.get(k1_new_ocr) is None

    # Persisting snapshot and loading with required OCR fingerprint filters stale OCR models (H18/H19)
    snap = tmp_path / "cache_snap.json"
    assert cache.save_json_snapshot(snap) == 1
    cache2 = SharedPdfGeometryCache()
    assert cache2.load_json_snapshot(snap, required_ocr_fingerprint="rapidocr-v7-sha2") == 0
    assert cache2.load_json_snapshot(snap, required_ocr_fingerprint="rapidocr-v6-sha1") == 1

    # Explicit OCR invalidation + per-document memory release (H23/H24)
    assert cache.invalidate_ocr_model(keep_fingerprint="rapidocr-v7-sha2") == 1
    assert cache.stats().current_entries == 0

    # Byte-budget eviction caps peak memory
    for i in range(6):
        k = GeometryCacheKey(SHA_B, i, "rev-1", "ocr-1", "native_page")
        cache.put(k, {"data": "x" * 1000}, size_bytes=1200)
    st = cache.stats()
    assert st.current_bytes <= 4096
    assert st.evictions >= 2
    assert cache.release_source_runtime_memory(source_sha256=SHA_B) == st.current_entries
    assert cache.stats().current_bytes == 0


def test_resumable_batch_recovers_after_interruption_and_invalidates_changed_sha(tmp_path):
    ckpt = tmp_path / "batch_ckpt.json"
    cache = SharedPdfGeometryCache()
    items = (
        BatchWorkItem("doc-1", SHA_A),
        BatchWorkItem("doc-2", SHA_B),
    )

    # First run: doc-1 succeeds, doc-2 fails (simulated crash/interruption)
    attempts = []

    def run1(item: BatchWorkItem):
        attempts.append(item.item_id)
        cache.put(GeometryCacheKey(item.source_sha256, 0, "rev-1", "ocr-1", "native_page"), {"ok": True})
        if item.item_id == "doc-2":
            raise RuntimeError("simulated interruption")
        return {"rows": 10}

    s1 = run_resumable_batch(
        batch_id="bench-run-1",
        checkpoint_path=ckpt,
        items=items,
        processor=run1,
        geometry_cache=cache,
    )
    assert s1.newly_completed == 1 and s1.failed_items == 1 and s1.resumed_from_checkpoint == 0
    assert cache.stats().current_entries == 0  # memory released after each item

    # Second run: doc-1 resumes from checkpoint without re-running; doc-2 completes
    attempts.clear()

    def run2(item: BatchWorkItem):
        attempts.append(item.item_id)
        return {"rows": 22}

    s2 = run_resumable_batch(
        batch_id="bench-run-1",
        checkpoint_path=ckpt,
        items=items,
        processor=run2,
        geometry_cache=cache,
    )
    assert attempts == ["doc-2"]
    assert s2.resumed_from_checkpoint == 1
    assert s2.newly_completed == 1
    assert s2.failed_items == 0
    assert s2.results_by_item_id["doc-1"] == {"rows": 10}
    assert s2.results_by_item_id["doc-2"] == {"rows": 22}

    # Third run: if doc-1's SHA-256 changes, it MUST re-run (no stale reuse)
    attempts.clear()
    updated_items = (BatchWorkItem("doc-1", "9" * 64), BatchWorkItem("doc-2", SHA_B))
    s3 = run_resumable_batch(
        batch_id="bench-run-1",
        checkpoint_path=ckpt,
        items=updated_items,
        processor=run2,
    )
    assert attempts == ["doc-1"]
    assert s3.resumed_from_checkpoint == 1 and s3.newly_completed == 1


def test_pr_g_modules_have_zero_job_specific_rules():
    for fname in ("pb_shared_pdf_geometry_cache.py", "pb_batch_checkpoint_recovery.py"):
        p = Path(fname)
        assert shared_audit.audit_shared_source(p.read_text(encoding="utf-8"), filename=fname) == ()
