"""Integrity-before-hit, LRU eviction, and concurrency tests for Wave 5 rawdict cache."""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor

import fitz
import pytest

import pb_raster_text_corroboration_authority as rtc


def _sample_pdf_bytes(text: str = "WALL-W1") -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 40), text)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_rawdict_cache_verifies_integrity_before_hit():
    raw = _sample_pdf_bytes("DOOR-D1")
    sha = hashlib.sha256(raw).hexdigest()

    blocks, matrix = rtc._rawdict_words_blocks_cached(
        raw, revision_id="rev-w5-1", source_sha256=sha, page_number=1
    )
    assert isinstance(blocks, tuple) and len(blocks) >= 1
    assert isinstance(matrix, fitz.Matrix)

    # Even with the key warm in cache, tampered bytes MUST fail BEFORE any cache hit.
    with pytest.raises(ValueError, match="integrity_mismatch"):
        rtc._rawdict_words_blocks_cached(
            raw + b"tampered", revision_id="rev-w5-1", source_sha256=sha, page_number=1
        )

    # Mutable bytearray must also be rejected.
    with pytest.raises(ValueError, match="immutable_bytes"):
        rtc._rawdict_words_blocks_cached(
            bytearray(raw),  # type: ignore[arg-type]
            revision_id="rev-w5-1",
            source_sha256=sha,
            page_number=1,
        )


def test_rawdict_cache_concurrent_access_and_lru_bound():
    raw = _sample_pdf_bytes("CONCURRENT-W5")
    sha = hashlib.sha256(raw).hexdigest()

    def _call(idx: int):
        return rtc._rawdict_words_blocks_cached(
            raw, revision_id=f"rev-w5-c-{idx % 12}", source_sha256=sha, page_number=1
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_call, range(48)))
    assert len(results) == 48
    assert all(len(blocks) >= 1 for blocks, _ in results)
    assert len(rtc._RAWDICT_WORDS_BLOCKS_CACHE) <= rtc._RAWDICT_WORDS_BLOCKS_CACHE_MAX_PAGES
