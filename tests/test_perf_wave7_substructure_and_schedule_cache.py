"""Wave 7 parity & cache tests: schedule rawdict blocks cache and O(1) source-bytes integrity reuse."""

from __future__ import annotations

import hashlib

import fitz

from pb_schedule_opening_instance_binding_authority import (
    _SCHEDULE_RAWDICT_BLOCKS_CACHE,
    _schedule_rawdict_blocks_cached,
    _schedule_source_bytes_verified,
)
from pb_source_observation_authority import SourceObservationProducer


def _synthetic_schedule_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((40, 80), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_schedule_rawdict_blocks_cache_and_source_bytes_verification(monkeypatch):
    _SCHEDULE_RAWDICT_BLOCKS_CACHE.clear()
    pdf_a = _synthetic_schedule_pdf("DOOR SCHEDULE D01 2040x820")
    sha_a = hashlib.sha256(pdf_a).hexdigest()

    producer = SourceObservationProducer(producer_method="test", producer_version="1.0")
    producer._store.source_bytes_by_revision["rev-1"] = pdf_a
    assert _schedule_source_bytes_verified(producer._store, "rev-1", sha_a) is pdf_a
    # Swapped bytes must fail closed!
    producer._store.source_bytes_by_revision["rev-1"] = b"tampered"
    assert _schedule_source_bytes_verified(producer._store, "rev-1", sha_a) is None

    open_calls = 0
    real_open = fitz.open

    def counting_open(*args, **kwargs):
        nonlocal open_calls
        open_calls += 1
        return real_open(*args, **kwargs)

    monkeypatch.setattr(fitz, "open", counting_open)
    b1 = _schedule_rawdict_blocks_cached(pdf_a, revision_id="rev-1", source_sha256=sha_a, page_number=1)
    assert open_calls == 1 and b1 is not None
    b2 = _schedule_rawdict_blocks_cached(pdf_a, revision_id="rev-1", source_sha256=sha_a, page_number=1)
    assert open_calls == 1 and b2 is b1
