"""Integrity-before-hit, LRU eviction, and concurrency tests for Wave 7 schedule rawdict cache."""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor

import fitz

import pb_schedule_opening_instance_binding_authority as sched


def _sample_pdf_bytes(text: str = "W01 1200 1800") -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), text)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_schedule_rawdict_cache_verifies_integrity_before_hit():
    raw = _sample_pdf_bytes("D01 820 2040")
    sha = hashlib.sha256(raw).hexdigest()

    blocks = sched._schedule_rawdict_blocks_cached(
        raw, revision_id="rev-w7-1", source_sha256=sha, page_number=1
    )
    assert isinstance(blocks, tuple) and len(blocks) >= 1

    # Even with the key warm in cache, tampered bytes MUST return None BEFORE any cache hit.
    assert (
        sched._schedule_rawdict_blocks_cached(
            raw + b"tampered", revision_id="rev-w7-1", source_sha256=sha, page_number=1
        )
        is None
    )

    # Non-bytes payload must also fail closed.
    assert (
        sched._schedule_rawdict_blocks_cached(
            bytearray(raw),  # type: ignore[arg-type]
            revision_id="rev-w7-1",
            source_sha256=sha,
            page_number=1,
        )
        is None
    )


def test_schedule_rawdict_cache_concurrent_access_and_lru_bound():
    raw = _sample_pdf_bytes("CONCURRENT-W7")
    sha = hashlib.sha256(raw).hexdigest()

    def _call(idx: int):
        return sched._schedule_rawdict_blocks_cached(
            raw, revision_id=f"rev-w7-c-{idx % 12}", source_sha256=sha, page_number=1
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_call, range(48)))
    assert len(results) == 48
    assert all(isinstance(b, tuple) and len(b) >= 1 for b in results)
    assert len(sched._SCHEDULE_RAWDICT_BLOCKS_CACHE) <= sched._SCHEDULE_RAWDICT_BLOCKS_CACHE_MAX_PAGES
