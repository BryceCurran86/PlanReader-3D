"""Wave 5 parity & cache tests: bounded rawdict blocks cache and O(1) source-bytes integrity reuse."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import fitz

from pb_opening_elevation_frame_area_authority import (
    _source_bytes as _elev_source_bytes,
)
from pb_physical_opening_viewport_scope_authority import _producer_source_bytes
from pb_raster_text_corroboration_authority import (
    _RAWDICT_WORDS_BLOCKS_CACHE,
    _rawdict_words_blocks_cached,
)
from pb_source_observation_authority import SourceObservationProducer


def _synthetic_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((50, 100), text, fontsize=12)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_rawdict_words_blocks_cache_reuses_decode_and_isolates_by_sha(monkeypatch):
    _RAWDICT_WORDS_BLOCKS_CACHE.clear()
    pdf_a = _synthetic_pdf_bytes("ROOM 101 FLOOR 2400")
    sha_a = hashlib.sha256(pdf_a).hexdigest()
    pdf_b = _synthetic_pdf_bytes("ELEVATION 2700")
    sha_b = hashlib.sha256(pdf_b).hexdigest()

    open_calls = 0
    real_open = fitz.open

    def counting_open(*args, **kwargs):
        nonlocal open_calls
        open_calls += 1
        return real_open(*args, **kwargs)

    monkeypatch.setattr(fitz, "open", counting_open)

    b1, m1 = _rawdict_words_blocks_cached(pdf_a, revision_id="rev-a", source_sha256=sha_a, page_number=1)
    assert open_calls == 1
    assert len(b1) >= 1 and isinstance(m1, fitz.Matrix)

    # Second lookup for same immutable (revision, sha256, page) hits cache (0 PDF opens).
    b2, m2 = _rawdict_words_blocks_cached(pdf_a, revision_id="rev-a", source_sha256=sha_a, page_number=1)
    assert open_calls == 1
    assert b2 is b1 and m2 == m1

    # Different SHA-256 must NOT hit cache.
    b3, _m3 = _rawdict_words_blocks_cached(pdf_b, revision_id="rev-a", source_sha256=sha_b, page_number=1)
    assert open_calls == 2
    assert b3 is not b1


def test_opening_authority_source_bytes_o1_hit_and_tamper_rejection():
    producer = SourceObservationProducer(producer_method="test", producer_version="1.0")
    payload = b"%PDF-1.4 opening authority bytes" * 50
    digest = hashlib.sha256(payload).hexdigest()
    producer._store.source_bytes_by_revision["rev-1"] = payload
    fake_vis = SimpleNamespace(_producer=producer)

    assert _elev_source_bytes(fake_vis, revision_id="rev-1", source_sha256=digest) is payload
    assert _producer_source_bytes(fake_vis, "rev-1", digest) is payload

    # Swapped bytes on same revision_id must fail closed (return None).
    producer._store.source_bytes_by_revision["rev-1"] = b"tampered"
    assert _elev_source_bytes(fake_vis, revision_id="rev-1", source_sha256=digest) is None
    assert _producer_source_bytes(fake_vis, "rev-1", digest) is None
