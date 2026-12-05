"""Owner-private opt-in raw OCR cache; never persists source authorization.

The owner launcher must independently verify all model/config/runtime assets
and supply their combined fingerprint. No automatic activation by OCR callers.
Uses the existing pinned-app private native checkpoint scope.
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

from pb_owner_native_page_checkpoint import _APP, _ROOT, _private_directory, _read, _publish

_MODEL = ContextVar("owner_verified_ocr_model", default=None)
_UNSET = object()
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


def _publish_bounded(target, data):
    """Serialize cooperative OCR writers; leave other checkpoint types alone."""
    import fcntl

    directory = target.parent
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(directory / ".ocr-lock", flags, 0o600), "r+b") as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise ValueError("untrusted OCR cache lock")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        count = 0
        size = 0
        cutoff = time.time() - _MAX_AGE_SECONDS
        # Finish the expiry scan before quota admission, even when full.
        with os.scandir(directory) as entries:
            for entry in entries:
                if not re.fullmatch(r"[0-9a-f]{64}\.ocr", entry.name):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                            and not info.st_mode & 0o077 and info.st_nlink == 1
                            and info.st_mtime < cutoff):
                        os.unlink(entry.path)
                except FileNotFoundError:
                    continue
        with os.scandir(directory) as entries:
            for entry in entries:
                if not re.fullmatch(r"[0-9a-f]{64}\.ocr", entry.name):
                    continue
                if entry.name == target.name:
                    continue
                info = entry.stat(follow_symlinks=False)
                count += 1
                size += info.st_size
                if count >= _ENTRY_LIMIT or size + len(data) > _TOTAL_LIMIT:
                    return
        if count + 1 <= _ENTRY_LIMIT and size + len(data) <= _TOTAL_LIMIT:
            _publish(target, data, replace_invalid=True)


def cached_rapidocr_lines(pixel_context, *, backend_version, compute, model_fingerprint=_UNSET):
    """Cache exact immutable raw readings; all later source gates still run."""
    model = _MODEL.get() if model_fingerprint is _UNSET else model_fingerprint
    root, app = os.environ.get(_ROOT), os.environ.get(_APP)
    if not isinstance(model, str) or not re.fullmatch(r"[0-9a-f]{64}", model) or not root or not app:
        return compute()
    try:
        import numpy
        import onnxruntime
        import PIL
        directory = _private_directory(Path(root))
        key = _read(directory / ".local-key", 32)
        if len(key) != 32 or not re.fullmatch(r"(?:archive-sha256:[0-9a-f]{64}|[0-9a-f]{40})", app):
            raise ValueError("invalid OCR checkpoint context")
        context = json.dumps(["rapidocr-raw-v1", app, model, backend_version,
                              sys.version, sys.platform, numpy.__version__,
                              onnxruntime.__version__, PIL.__version__, pixel_context],
                             allow_nan=False, separators=(",", ":")).encode()
        target = directory / (hashlib.sha256(context).hexdigest() + ".ocr")
        try:
            data = _read(target, _LIMIT)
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
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return result
