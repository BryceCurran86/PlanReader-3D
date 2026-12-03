from hashlib import sha256
import os
from pathlib import Path

import fitz
import pytest

import pb_source_observation_authority as authority
from pb_owner_native_page_checkpoint import native_page_checkpoint_scope

pytestmark = pytest.mark.skipif(os.name != "posix", reason="private POSIX cache")


def _pdf():
    with fitz.open() as doc:
        for index in range(2):
            page = doc.new_page()
            page.draw_rect(fitz.Rect(20, 30, 100 + index, 120), color=(0.1, 0.2, 0.3))
            page.insert_text((50, 60), f"Room {index + 1}")
        return doc.tobytes()


def _ingest(payload, method="live-physical-net-wall"):
    producer = authority.SourceObservationProducer(producer_method=method, producer_version="test")
    return producer.ingest_native_pdf_bytes(document_id="test", source_bytes=payload,
                                           source_locator="memory://test.pdf")


def test_native_page_checkpoint_rebuilds_identical_authority(tmp_path, monkeypatch):
    payload = _pdf()
    calls = []
    original = authority.extract_native_page
    def count(page):
        calls.append(page.number)
        return original(page)
    monkeypatch.setattr(authority, "extract_native_page", count)
    cache = tmp_path / "cache"
    with native_page_checkpoint_scope(cache, "1" * 40):
        cold = _ingest(payload)
        assert calls == [0, 1]
        calls.clear()
        warm = _ingest(payload)
        assert calls == []
        assert warm == cold
        # Independent coverage producer never uses the raw cache.
        _ingest(payload, method="owner-native-source-execution-coverage")
        assert calls == [0, 1]
    calls.clear()
    with native_page_checkpoint_scope(cache, "2" * 40):
        assert _ingest(payload) == cold
        assert calls == [0, 1]


def test_interrupted_native_page_extraction_reuses_only_completed_pages(tmp_path, monkeypatch):
    payload = _pdf()
    original = authority.extract_native_page
    calls = []
    def interrupted(page):
        if page.number == 1:
            raise KeyboardInterrupt()
        return original(page)
    cache = tmp_path / "cache"
    with native_page_checkpoint_scope(cache, "1" * 40):
        monkeypatch.setattr(authority, "extract_native_page", interrupted)
        with pytest.raises(KeyboardInterrupt):
            _ingest(payload)
        assert len(list(cache.glob("*.page"))) == 1
        def resumed(page):
            calls.append(page.number)
            return original(page)
        monkeypatch.setattr(authority, "extract_native_page", resumed)
        warm = _ingest(payload)
        assert calls == [1]
    assert warm == _ingest(payload)


def test_tampered_page_checkpoint_is_never_used(tmp_path, monkeypatch):
    payload = _pdf()
    calls = []
    original = authority.extract_native_page
    def count(page):
        calls.append(page.number)
        return original(page)
    monkeypatch.setattr(authority, "extract_native_page", count)
    cache = tmp_path / "cache"
    with native_page_checkpoint_scope(cache, "1" * 40):
        cold = _ingest(payload)
        for path in cache.glob("*.page"):
            data = path.read_bytes()
            path.write_bytes(data[:-1] + b"x")
        calls.clear()
        assert _ingest(payload) == cold
        assert calls == [0, 1]
        calls.clear()
        assert _ingest(payload) == cold
        assert calls == []  # repaired entries really persist for the next run


def test_checkpoint_path_cannot_overlap_protected_input(tmp_path):
    protected = tmp_path / "source"
    protected.mkdir()
    with pytest.raises(ValueError, match="overlaps"):
        with native_page_checkpoint_scope(protected / "cache", "1" * 40, protected_roots=(protected,)):
            pytest.fail("protected path accepted")
    assert not (protected / "cache").exists()
    open_cache = tmp_path / "public"
    open_cache.mkdir(mode=0o755)
    with pytest.raises(ValueError, match="owner-private"):
        with native_page_checkpoint_scope(open_cache, "1" * 40):
            pytest.fail("non-private path accepted")


def test_prewarm_one_page_then_ingest_skips_only_prepared_page(tmp_path, monkeypatch):
    from pb_owner_native_page_checkpoint import prewarm_native_pages
    payload = _pdf()
    pdf = tmp_path / "original.pdf"
    pdf.write_bytes(payload)
    digest = sha256(payload).hexdigest()
    cache = tmp_path / "cache"
    with native_page_checkpoint_scope(cache, "1" * 40):
        receipt = prewarm_native_pages(pdf_path=pdf, source_sha256=digest,
                                      page_count=2, page_numbers=(2,))
        assert receipt["prepared_pages"] == [2]
        assert receipt["measurement_authority_granted"] is False
        assert receipt["benchmark_score_granted"] is False
        original = authority.extract_native_page
        calls = []
        def count(page):
            calls.append(page.number)
            return original(page)
        monkeypatch.setattr(authority, "extract_native_page", count)
        warm = _ingest(payload)
        assert calls == [0]
        with pytest.raises(ValueError, match="unique"):
            prewarm_native_pages(pdf_path=pdf, source_sha256=digest, page_count=2, page_numbers=(1, 1))
        with pytest.raises(ValueError, match="digest mismatch"):
            prewarm_native_pages(pdf_path=pdf, source_sha256="0" * 64, page_count=2, page_numbers=(1,))
    assert warm == _ingest(payload)


def test_native_tuple_hook_matches_legacy_recursive_decoder():
    import json
    from pb_owner_native_page_checkpoint import _pack, _unpack, _native_tuple_object_hook
    raw = {"paths": [{"items": [(1, [2, (3, 4)])], "label": "m²"}], "none": None}
    encoded = json.dumps(_pack(raw))
    assert json.loads(encoded, object_hook=_native_tuple_object_hook) == _unpack(json.loads(encoded)) == raw
    with pytest.raises(ValueError):
        json.loads('{"$tuple":[],"unexpected":1}', object_hook=_native_tuple_object_hook)
