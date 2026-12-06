import os
import sys
from types import SimpleNamespace

import pytest

from pb_owner_native_page_checkpoint import native_page_checkpoint_scope
from pb_private_ocr_checkpoint import cached_rapidocr_lines, verified_ocr_checkpoint_scope
from pb_portable_raster_ocr_authority import OCRLine


@pytest.mark.skipif(os.name != "posix", reason="existing owner-private checkpoint scope requires POSIX")
def test_private_ocr_checkpoint_reuse_and_tamper(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(__version__="test"))
    calls = []
    reading = (OCRLine("WALL", .9, (1.,2.,3.,4.), (1.,2.,3.,4.)),)
    def compute():
        calls.append(1)
        return reading
    def read():
        return cached_rapidocr_lines(("config","pixels",(10,10,3),144.,True),
                                     backend_version="test", compute=compute)
    assert read() == reading
    root = tmp_path / "private"
    with native_page_checkpoint_scope(root, "a"*40):
        with verified_ocr_checkpoint_scope("b"*64):
            assert read() == reading
        with verified_ocr_checkpoint_scope("b"*64):
            assert read() == reading
            assert len(calls) == 2
            file = next(root.glob("*.ocr"))
            file.write_bytes(b"tampered")
            assert read() == reading
            assert len(calls) == 3
        with verified_ocr_checkpoint_scope("c"*64):
            assert read() == reading
            assert len(calls) == 4


@pytest.mark.skipif(os.name != "posix", reason="POSIX private checkpoint")
def test_ocr_quota_preserves_hits_and_other_checkpoints(tmp_path, monkeypatch):
    import pb_private_ocr_checkpoint as cache
    monkeypatch.setattr(cache, "_ENTRY_LIMIT", 1)
    first = tmp_path / ("a" * 64 + ".ocr")
    second = tmp_path / ("b" * 64 + ".ocr")
    native = tmp_path / ("c" * 64 + ".page")
    native.write_bytes(b"native")
    cache._publish_bounded(first, b"first")
    cache._publish_bounded(second, b"second")
    assert first.read_bytes() == b"first"
    assert not second.exists()
    assert native.read_bytes() == b"native"
    cache._publish_bounded(first, b"replacement")
    assert first.read_bytes() == b"replacement"
    monkeypatch.setattr(cache, "_TOTAL_LIMIT", 2)
    cache._publish_bounded(first, b"oversize")
    assert first.read_bytes() == b"replacement"


@pytest.mark.skipif(os.name != "posix", reason="POSIX private checkpoint")
def test_expired_ocr_entries_release_quota_only(tmp_path, monkeypatch):
    import time
    import pb_private_ocr_checkpoint as cache
    monkeypatch.setattr(cache, "_ENTRY_LIMIT", 1)
    old = tmp_path / ("a" * 64 + ".ocr")
    new = tmp_path / ("b" * 64 + ".ocr")
    native = tmp_path / ("c" * 64 + ".page")
    cache._publish_bounded(old, b"old")
    native.write_bytes(b"native")
    expired = time.time() - cache._MAX_AGE_SECONDS - 10
    os.utime(old, (expired, expired))
    os.utime(native, (expired, expired))
    cache._publish_bounded(new, b"new")
    assert not old.exists()
    assert new.read_bytes() == b"new"
    assert native.read_bytes() == b"native"
