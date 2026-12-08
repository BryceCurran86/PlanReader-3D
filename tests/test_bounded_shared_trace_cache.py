import hashlib
from dataclasses import replace
import pb_external_footprint_first_trace as footprint
from pb_live_trace_history import prune_inactive_trace_state
from pb_next_wall_ring_preview import LayeredPieceCache

def test_shared_footprint_cache_reuses_pages_and_separates_options(monkeypatch):
    raw = b"immutable source"
    sha = hashlib.sha256(raw).hexdigest()
    calls = []
    def produce(data, *, source_sha256, page_indices, require_native_edge_support):
        calls.append((tuple(page_indices), require_native_edge_support))
        return tuple(footprint.ExternalFootprintTrace(source_sha256, i, "CANDIDATE", "review only") for i in page_indices)
    footprint.clear_footprint_trace_cache()
    monkeypatch.setattr(footprint, "_trace_external_footprint_uncached", produce)
    try:
        first = footprint.trace_external_footprint_first(raw, source_sha256=sha, page_indices=(0,1))
        second = footprint.trace_external_footprint_first(raw, source_sha256=sha, page_indices=(1,0,2))
        assert second[:2] == first[::-1]
        assert calls == [((0,1),False),((2,),False)]
        footprint.trace_external_footprint_first(raw, source_sha256=sha, page_indices=(0,), require_native_edge_support=True)
        assert calls[-1] == ((0,),True)
        import pytest
        with pytest.raises(ValueError):
            footprint.trace_external_footprint_first(b"changed", source_sha256=sha, page_indices=(0,))
    finally:
        footprint.clear_footprint_trace_cache()

def test_ui_large_artifacts_are_page_bounded():
    state = {"live_trace_history_old": (b"old",), "source_native_wall_trace_1": {},
             "live_trace_history_current": (), "source_native_wall_trace_2": {},
             "unrelated": 4}
    prune_inactive_trace_state(state, history_key="live_trace_history_current", trace_key="source_native_wall_trace_2")
    assert set(state) == {"live_trace_history_current", "source_native_wall_trace_2", "unrelated"}

def test_piece_cache_replacement_does_not_double_count():
    cache = LayeredPieceCache(max_bytes=4096)
    cache._put("key", "source", ())
    size = cache.stored_bytes
    cache._put("key", "source", ())
    assert len(cache) == 1 and cache.stored_bytes == size > 0
    cache.clear()
    assert cache.stored_bytes == 0
