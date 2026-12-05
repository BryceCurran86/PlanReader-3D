"""Owner-private opt-in raw OCR cache; never persists source authorization.

The owner launcher must independently verify all model/config/runtime assets
and supply their combined fingerprint. No automatic activation by OCR callers.
Uses a dedicated pinned-app OCR scope on POSIX or Windows; legacy native
scope is retained for explicit preverified test/compatibility callers.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import sys
import stat
import time
import secrets

from pb_owner_native_page_checkpoint import _APP, _ROOT, _private_directory, _read, _publish

_MODEL = ContextVar("owner_verified_ocr_model", default=None)
_UNSET = object()
_OCR_ROOT = "PB_OWNER_OCR_CACHE"
_OCR_APP = "PB_OWNER_OCR_CACHE_APP"
_LIMIT = 1024 * 1024
_TOTAL_LIMIT = 128 * 1024 * 1024
_ENTRY_LIMIT = 4096
_MAX_AGE_SECONDS = 30 * 24 * 60 * 60


@contextmanager
def verified_ocr_checkpoint_scope(model_assets_sha256: str):
    """Caller must verify exact model files/configuration before entry."""
    if not re.fullmatch(r"[0-9a-f]{64}", model_assets_sha256):
        raise ValueError("OCR checkpoint requires verified model asset SHA-256")
    if not os.environ.get(_ROOT) or not os.environ.get(_APP):
        raise ValueError("OCR checkpoint requires pinned owner-native scope")
    token = _MODEL.set(model_assets_sha256)
    try:
        yield
    finally:
        _MODEL.reset(token)


def _decode(body):
    from pb_portable_raster_ocr_authority import OCRLine

    rows = json.loads(body)
    if type(rows) is not list:
        raise ValueError("invalid OCR checkpoint rows")
    out = []
    for row in rows:
        if type(row) is not dict or set(row) != {"text","confidence","bbox_px","bbox_pt"}:
            raise ValueError("invalid OCR checkpoint row")
        if type(row["text"]) is not str:
            raise ValueError("invalid OCR text")
        conf = row["confidence"]
        if conf is not None and (type(conf) not in (int,float) or not 0 <= conf <= 1):
            raise ValueError("invalid OCR confidence")
        def box(value):
            if (type(value) is not list or len(value) != 4
                    or any(type(x) not in (int,float) or not math.isfinite(x) for x in value)):
                raise ValueError("invalid OCR box")
            return tuple(value)
        out.append(OCRLine(row["text"], conf, box(row["bbox_px"]),
                           None if row["bbox_pt"] is None else box(row["bbox_pt"])))
    return tuple(out)


def _storage_directory(root):
    if os.name == "nt":
        from pb_windows_private_ocr_storage import private_directory
        return private_directory(root)
    return _private_directory(root)


def _storage_read(path, limit):
    if os.name == "nt":
        from pb_windows_private_ocr_storage import read
        return read(path, limit)
    return _read(path, limit)


def _stored_payload(data):
    if os.name == "nt":
        from pb_windows_private_ocr_storage import seal
        return seal(data)
    return data


def _storage_publish(path, payload):
    if os.name == "nt":
        from pb_windows_private_ocr_storage import publish_encrypted
        publish_encrypted(path, payload)
    else:
        _publish(path, payload, replace_invalid=True)


@contextmanager
def _writer_lock(directory):
    if os.name == "nt":
        from pb_windows_private_ocr_storage import writer_lock
        with writer_lock(directory):
            yield
        return

    import fcntl
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(directory / ".ocr-lock", flags, 0o600), "r+b") as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise ValueError("untrusted OCR cache lock")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def _trusted_for_expiry(path, info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return False
    if os.name == "nt":
        from pb_windows_private_ocr_storage import trusted_file
        checked = trusted_file(path)
        return (checked.st_dev, checked.st_ino) == (info.st_dev, info.st_ino)
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


@contextmanager
def ocr_checkpoint_scope(root, app_identity, *, model_manifest=None,
                         manifest_sha256=None, protected_roots=()):
    """Explicit launcher-owned scope; inherited by child processes."""
    from pb_ocr_model_fingerprint import MANIFEST_ENV, MANIFEST_SHA_ENV, validate_manifest_pin

    names = (_OCR_ROOT, _OCR_APP, MANIFEST_ENV, MANIFEST_SHA_ENV)
    prior = {name: os.environ.get(name) for name in names}
    try:
        for name in names:
            os.environ.pop(name, None)
        if root is None:
            if model_manifest is not None or manifest_sha256 is not None:
                raise ValueError("OCR manifest requires explicit cache directory")
        else:
            if model_manifest is None or manifest_sha256 is None:
                raise ValueError("OCR cache requires independently pinned model manifest")
            if not re.fullmatch(r"(?:archive-sha256:[0-9a-f]{64}|[0-9a-f]{40})", app_identity):
                raise ValueError("OCR cache requires exact app identity")
            manifest = validate_manifest_pin(model_manifest, manifest_sha256)
            destination = Path(root).absolute()
            if any(p.is_symlink() for p in (destination, *destination.parents)):
                raise ValueError("symbolic OCR cache path")
            for protected in (*protected_roots, manifest):
                if protected is None:
                    continue
                protected = Path(protected).resolve()
                resolved = destination.resolve()
                if resolved.is_relative_to(protected) or protected.is_relative_to(resolved):
                    raise ValueError("OCR cache overlaps protected path")
            if os.name == "nt":
                from pb_windows_private_ocr_storage import create_private_directory
                directory = create_private_directory(destination)
            else:
                destination.mkdir(mode=0o700, exist_ok=True)
                directory = _private_directory(destination)
            with _writer_lock(directory):
                key_path = directory / ".local-key"
                if not key_path.exists():
                    _storage_publish(key_path, _stored_payload(secrets.token_bytes(32)))
                if len(_storage_read(key_path, 32)) != 32:
                    raise ValueError("invalid private OCR checkpoint key")
            os.environ.update({
                _OCR_ROOT: str(directory), _OCR_APP: app_identity,
                MANIFEST_ENV: str(manifest), MANIFEST_SHA_ENV: manifest_sha256,
            })
        yield
    finally:
        for name, value in prior.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _publish_bounded(target, data):
    """Serialize cooperative writers; quota counts actual on-disk payload bytes."""
    directory = target.parent
    payload = _stored_payload(data)
    with _writer_lock(directory):
        count = 0
        size = 0
        cutoff = time.time() - _MAX_AGE_SECONDS
        with os.scandir(directory) as entries:
            for entry in entries:
                if not re.fullmatch(r"[0-9a-f]{64}\.ocr", entry.name):
                    continue
                try:
                    info = os.stat(entry.path, follow_symlinks=False)
                    if info.st_mtime < cutoff and _trusted_for_expiry(entry.path, info):
                        os.unlink(entry.path)
                except (FileNotFoundError, ValueError):
                    continue
        with os.scandir(directory) as entries:
            for entry in entries:
                if not re.fullmatch(r"[0-9a-f]{64}\.ocr", entry.name):
                    continue
                if entry.name == target.name:
                    continue
                info = os.stat(entry.path, follow_symlinks=False)
                count += 1
                size += info.st_size
                if count >= _ENTRY_LIMIT or size + len(payload) > _TOTAL_LIMIT:
                    return
        if count + 1 <= _ENTRY_LIMIT and size + len(payload) <= _TOTAL_LIMIT:
            _storage_publish(target, payload)


def cached_rapidocr_lines(pixel_context, *, backend_version, compute, model_fingerprint=_UNSET):
    """Cache exact immutable raw readings; all later source gates still run."""
    model = _MODEL.get() if model_fingerprint is _UNSET else model_fingerprint
    if model_fingerprint is _UNSET:
        root, app = os.environ.get(_ROOT), os.environ.get(_APP)
    else:
        root, app = os.environ.get(_OCR_ROOT), os.environ.get(_OCR_APP)
    if not isinstance(model, str) or not re.fullmatch(r"[0-9a-f]{64}", model) or not root or not app:
        return compute()
    try:
        import numpy
        import onnxruntime
        import PIL
        directory = _storage_directory(Path(root))
        key = _storage_read(directory / ".local-key", 32)
        if len(key) != 32 or not re.fullmatch(r"(?:archive-sha256:[0-9a-f]{64}|[0-9a-f]{40})", app):
            raise ValueError("invalid OCR checkpoint context")
        context = json.dumps(["rapidocr-raw-v1", app, model, backend_version,
                              sys.version, sys.platform, numpy.__version__,
                              onnxruntime.__version__, PIL.__version__, pixel_context],
                             allow_nan=False, separators=(",", ":")).encode()
        target = directory / (hashlib.sha256(context).hexdigest() + ".ocr")
        try:
            data = _storage_read(target, _LIMIT)
            sig, body = data[:32], data[32:]
            if (hmac.compare_digest(sig, hmac.digest(key, context + body, "sha256"))
                    and target.stat(follow_symlinks=False).st_mtime >= time.time() - _MAX_AGE_SECONDS):
                return _decode(body)
        except (OSError, ValueError, TypeError, RecursionError):
            pass
    except (ImportError, OSError, ValueError, TypeError, RecursionError):
        return compute()
    result = compute()
    try:
        body = json.dumps([asdict(row) for row in result], allow_nan=False,
                          separators=(",", ":")).encode()
        if len(body) + 32 <= _LIMIT:
            _publish_bounded(target, hmac.digest(key, context + body, "sha256") + body)
    except (ImportError, OSError, ValueError, TypeError, RecursionError):
        pass
    return result
