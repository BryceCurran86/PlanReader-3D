"""Exercise real Windows DPAPI, DACL, private persistence and fail-closed reads."""
import hashlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows native OCR storage")


def test_windows_private_ocr_round_trip_and_tamper(tmp_path, monkeypatch):
    import pb_private_ocr_checkpoint as cache
    from pb_portable_raster_ocr_authority import OCRLine
    from pb_windows_private_ocr_storage import create_private_directory, read, seal, writer_lock, publish_encrypted

    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(__version__="test"))
    root = tmp_path / "private-ocr"
    create_private_directory(root)
    key = b"k" * 32
    with writer_lock(root):
        publish_encrypted(root / ".local-key", seal(key))
    assert read(root / ".local-key", 32) == key
    assert key not in (root / ".local-key").read_bytes()
    monkeypatch.setenv(cache._OCR_ROOT, str(root))
    monkeypatch.setenv(cache._OCR_APP, "a" * 40)
    calls = []
    rows = (OCRLine("PRIVATE PLAN LABEL", .95, (1., 2., 3., 4.), (1., 2., 3., 4.)),)

    def compute():
        calls.append(1)
        return rows

    def lookup(fingerprint="b" * 64):
        return cache.cached_rapidocr_lines(("pixels", (10, 10, 3), 150., True),
                                           backend_version="test", compute=compute,
                                           model_fingerprint=fingerprint)
    assert lookup() == lookup() == rows
    assert len(calls) == 1
    target = next(root.glob("*.ocr"))
    assert b"PRIVATE PLAN LABEL" not in target.read_bytes()
    target.write_bytes(b"tampered")
    assert lookup() == rows
    assert len(calls) == 2
    assert lookup("c" * 64) == rows
    assert len(calls) == 3
    assert lookup(None) == rows
    assert len(calls) == 4


def test_windows_scope_and_expiry(tmp_path, monkeypatch):
    import pb_private_ocr_checkpoint as cache
    from pb_windows_private_ocr_storage import private_directory, read
    import time

    manifest = tmp_path / "model.json"
    roles = {name: {"path": name, "sha256": "a" * 64}
             for name in ("config", "registry", "det", "cls", "rec")}
    payload = json.dumps({"rapidocr_version": "test", "assets": roles,
                          "characters_sha256": "b" * 64}).encode()
    manifest.write_bytes(payload)
    root = tmp_path / "ocr"
    with cache.ocr_checkpoint_scope(root, "a" * 40, model_manifest=manifest,
                                    manifest_sha256=hashlib.sha256(payload).hexdigest()):
        assert Path(os.environ[cache._OCR_ROOT]) == root
        assert private_directory(root) == root
        assert len(read(root / ".local-key", 32)) == 32
        monkeypatch.setattr(cache, "_ENTRY_LIMIT", 1)
        old = root / ("a" * 64 + ".ocr")
        new = root / ("b" * 64 + ".ocr")
        cache._publish_bounded(old, b"old")
        cache._publish_bounded(new, b"new")
        assert read(old, 16) == b"old" and not new.exists()
        expired = time.time() - cache._MAX_AGE_SECONDS - 10
        os.utime(old, (expired, expired))
        cache._publish_bounded(new, b"new")
        assert not old.exists() and read(new, 16) == b"new"
    assert cache._OCR_ROOT not in os.environ


def test_existing_unprotected_windows_folder_is_not_reconfigured(tmp_path):
    from pb_windows_private_ocr_storage import create_private_directory
    root = tmp_path / "ordinary"
    root.mkdir()
    with pytest.raises((ValueError, OSError)):
        create_private_directory(root)
