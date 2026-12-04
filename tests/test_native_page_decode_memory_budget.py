"""Native decode cache memory bounds do not truncate source primitives."""
from pb_source_observation_authority import (
    SourceObservationProducer, _NativePageDecodeCacheEntry,
)
import pb_source_observation_authority as authority


def test_native_decode_budget_evicts_lru_without_truncating_entries(monkeypatch):
    monkeypatch.setattr(authority, "_NATIVE_PAGE_DECODE_CACHE_MAX_ITEMS", 5)
    producer = SourceObservationProducer(producer_method="test", producer_version="1")
    item = ("1", "page:1", "native_pdf_segment", "segment:1", "", (0., 0., 1., 1.))
    first = _NativePageDecodeCacheEntry(False, (item,) * 2)
    second = _NativePageDecodeCacheEntry(False, (item,) * 2)
    third = _NativePageDecodeCacheEntry(False, (item,) * 3)
    producer._remember_native_page("source", 1, first)
    producer._remember_native_page("source", 2, second)
    assert producer._cached_native_page("source", 1) is first
    producer._remember_native_page("source", 3, third)
    assert producer._cached_native_page("source", 2) is None
    assert producer._cached_native_page("source", 1) is first
    assert producer._cached_native_page("source", 3) is third
    oversized = _NativePageDecodeCacheEntry(False, (item,) * 6)
    producer._remember_native_page("source", 4, oversized)
    assert producer._cached_native_page("source", 4) is None
    assert len(oversized.pending_items) == 6
    assert not producer._native_page_decode_cache
