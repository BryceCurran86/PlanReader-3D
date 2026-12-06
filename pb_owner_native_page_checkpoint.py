"""Opt-in owner-private raw page checkpoints; never serialize measurement authority.

The pinned offline launcher owns this cache. It is not a public import format
or a security boundary against equal-privilege code. Ordinary producers and
independent native coverage verification do not use it.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile

_ROOT = "PB_OWNER_NATIVE_PAGE_CACHE"
_APP = "PB_OWNER_NATIVE_PAGE_CACHE_APP"
_LIMIT = 128 * 1024 * 1024


def _private_directory(root: Path) -> Path:
    root = root.absolute()
    if os.name == "nt":
        from pb_windows_private_checkpoint import verify_directory
        verify_directory(root)
        return root
    if os.name != "posix":
        raise ValueError("unsupported native page checkpoint platform")
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("symbolic native page checkpoint directory")
    info = root.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("native page checkpoint directory must be owner-private (0700)")
    return root


def _read(path: Path, limit: int) -> bytes:
    if os.name == "nt":
        from pb_windows_private_checkpoint import reject_reparse, verify_handle
        import msvcrt
        reject_reparse(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if os.name == "nt":
            verify_handle(msvcrt.get_osfhandle(stream.fileno()))
            reject_reparse(path)
            private = os.path.samestat(info, path.lstat())
        else:
            private = info.st_uid == os.getuid() and not info.st_mode & 0o077
        if (not private or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1 or info.st_size > limit):
            raise ValueError("untrusted native page checkpoint file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversized native page checkpoint")
    return data


def _publish(path: Path, data: bytes, *, replace_invalid: bool = False) -> None:
    staged = None
    try:
        _private_directory(path.parent)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            staged = Path(stream.name)
            if os.name == "nt":
                import msvcrt
                from pb_windows_private_checkpoint import verify_handle
                verify_handle(msvcrt.get_osfhandle(stream.fileno()))
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if replace_invalid:
            # Recomputed deterministic raw/geometry entries can replace a bad
            # receipt. Rename never follows a destination symlink. A racing
            # reader sees only a complete old or complete new entry.
            os.replace(staged, path)
        else:
            try:
                if os.name == "nt":
                    os.rename(staged, path)
                else:
                    os.link(staged, path)
            except FileExistsError:
                pass  # another worker published a create-only receipt first
        if os.name == "posix":
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


@contextmanager
def native_page_checkpoint_scope(root: Path | None, app_identity: str, *, protected_roots=()):
    """Enable only after app/network checks; keep raw source data out of app tree."""
    prior = {k: os.environ.get(k) for k in (_ROOT, _APP)}
    try:
        for k in prior:
            os.environ.pop(k, None)
        if root is not None:
            if not re.fullmatch(r"(?:archive-sha256:[0-9a-f]{64}|[0-9a-f]{40})", app_identity):
                raise ValueError("native page checkpoint requires exact app identity")
            destination = root.absolute()
            if any(p.is_symlink() for p in (destination, *destination.parents)):
                raise ValueError("symbolic native page checkpoint directory")
            for protected in protected_roots:
                protected = Path(protected).resolve()
                if (destination.resolve().is_relative_to(protected)
                        or protected.is_relative_to(destination.resolve())):
                    raise ValueError("native page checkpoint overlaps protected path")
            if os.name not in ("posix", "nt"):
                raise ValueError("unsupported native page checkpoint platform")
            if os.name == "nt":
                from pb_windows_private_checkpoint import reject_reparse
                reject_reparse(destination.parent)
            destination.mkdir(mode=0o700, exist_ok=True)
            destination = _private_directory(destination)
            key_path = destination / ".local-key"
            if not key_path.exists():
                _publish(key_path, secrets.token_bytes(32))
            if len(_read(key_path, 32)) != 32:
                raise ValueError("invalid native page checkpoint key")
            os.environ[_ROOT], os.environ[_APP] = str(destination), app_identity
        yield
    finally:
        for k, value in prior.items():
            if value is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = value


def _pack(value):
    if type(value) is tuple:
        return {"$tuple": [_pack(v) for v in value]}
    if type(value) is list:
        return [_pack(v) for v in value]
    if type(value) is dict:
        if "$tuple" in value or any(type(k) is not str for k in value):
            raise ValueError("unsupported raw page mapping")
        return {k: _pack(v) for k, v in value.items()}
    if value is None or type(value) in (str, bool, int, float):
        return value
    raise ValueError("unsupported raw page value")


def _unpack(value):
    if type(value) is list:
        return [_unpack(v) for v in value]
    if type(value) is dict:
        if "$tuple" in value:
            if set(value) != {"$tuple"} or type(value["$tuple"]) is not list:
                raise ValueError("invalid raw page tuple")
            return tuple(_unpack(v) for v in value["$tuple"])
        return {k: _unpack(v) for k, v in value.items()}
    return value


def _native_tuple_object_hook(value):
    # JSON decodes children before their enclosing object. Reconstruct tuple
    # markers there, avoiding a second Python traversal of every scalar in
    # large CAD arrays. Keep the exact marker validation of _unpack.
    if "$tuple" in value:
        if set(value) != {"$tuple"} or type(value["$tuple"]) is not list:
            raise ValueError("invalid raw page tuple")
        return tuple(value["$tuple"])
    return value


def _checkpoint_mac(key: bytes, context: bytes, body: bytes) -> bytes:
    """Authenticate the legacy context/body sequence without concatenating it."""
    mac = hmac.new(key, context, "sha256")
    mac.update(body)
    return mac.digest()


def cached_native_page(page, *, source_sha256: str, page_number: int, extract):
    """Cache only successfully extracted raw primitives; rebuild all authority."""
    root, app = os.environ.get(_ROOT), os.environ.get(_APP)
    if not root or not app:
        return extract(page)
    try:
        import fitz
        directory = _private_directory(Path(root))
        key = _read(directory / ".local-key", 32)
        if len(key) != 32 or not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
            raise ValueError("invalid native checkpoint context")
        if type(page_number) is not int or page_number < 1 or page.number != page_number - 1:
            raise ValueError("native checkpoint page mismatch")
        context = json.dumps(["native-raw-v1", app, source_sha256, page_number,
                              sys.version, fitz.VersionBind], separators=(",", ":")).encode()
        target = directory / (hashlib.sha256(context).hexdigest() + ".page")
        try:
            data = _read(target, _LIMIT)
            signature, body = data[:32], data[32:]
            if hmac.compare_digest(signature, _checkpoint_mac(key, context, body)):
                native = json.loads(body, object_hook=_native_tuple_object_hook)
                if type(native) is dict:
                    return native
        except (OSError, ValueError, TypeError, RecursionError):
            # Recover only by extracting the original again, never by
            # accepting an invalid or unreadable receipt.
            pass
    except (OSError, ValueError, TypeError, RecursionError):
        return extract(page)
    native = extract(page)
    try:
        body = json.dumps(_pack(native), ensure_ascii=True, allow_nan=False,
                          separators=(",", ":")).encode()
        if len(body) + 32 <= _LIMIT:
            _publish(target, _checkpoint_mac(key, context, body) + body, replace_invalid=True)
    except (OSError, ValueError, TypeError, RecursionError):
        pass  # cache availability never controls source evidence
    return native


def prewarm_native_pages(*, pdf_path: Path, source_sha256: str, page_count: int,
                         page_numbers: tuple[int, ...], prepare_visibility: bool = False) -> dict:
    """Prepare bounded raw page shards; no source seal or benchmark credit."""
    import fitz
    from pb_vector_geometry_v130 import extract_native_page
    from tools.gpt3_native_source_execution_coverage import _original_bytes
    from tools.gpt3_original_source_preflight import _stable_original_digest

    if not os.environ.get(_ROOT) or not os.environ.get(_APP):
        raise ValueError("prewarming requires an enabled native page checkpoint scope")
    if (not page_numbers or len(set(page_numbers)) != len(page_numbers)
            or any(type(p) is not int or not 1 <= p <= page_count for p in page_numbers)):
        raise ValueError("prewarming requires unique original page numbers")
    payload, identity = _original_bytes(pdf_path, source_sha256)
    if type(prepare_visibility) is not bool:
        raise ValueError("visibility preparation requires explicit boolean")
    prepared = []
    with fitz.open(stream=payload, filetype="pdf") as doc:
        if doc.page_count != page_count:
            raise ValueError("prewarming original page count mismatch")
        for number in page_numbers:
            page = doc[number - 1]
            native = cached_native_page(page, source_sha256=source_sha256, page_number=number,
                                        extract=extract_native_page)
            def unavailable(_page):
                raise ValueError("native page checkpoint could not be persisted")
            retained = cached_native_page(page, source_sha256=source_sha256, page_number=number,
                                          extract=unavailable)
            if retained != native:
                raise ValueError("native page checkpoint round trip differs")
            if prepare_visibility:
                from pb_source_visibility_authority import _checkpoint_source_visibility_page
                visibility = _checkpoint_source_visibility_page(
                    page, source_sha256=source_sha256, native_page=native,
                    source_native_finish_text_shadow=True,
                )
                restored = _checkpoint_source_visibility_page(
                    page, source_sha256=source_sha256, native_page=native,
                    source_native_finish_text_shadow=True, require_cached=True,
                )
                if restored != visibility:
                    raise ValueError("source visibility checkpoint round trip differs")
            prepared.append(number)
    if _stable_original_digest(pdf_path) != (source_sha256, identity):
        raise ValueError("original changed during native page preparation")
    report = {"source_sha256": source_sha256, "prepared_pages": prepared,
              "measurement_authority_granted": False, "benchmark_score_granted": False}
    if prepare_visibility:
        report["visibility_prepared_pages"] = prepared
    return report


# Geometry-only kernels: the surrounding producers must rebuild and validate
# all source ownership, host/frame, measurement and customer authority.
_GEOMETRY_STAGES = frozenset({"footprint", "wall-graph", "opening-edge-dedup",
                              "room-planar-faces", "finished-face-polygon", "figured-area",
                              "intersection-chunk", "wall-fragment-lineage",
                              "wall-snap", "wall-collinear-merge", "raster-opening-primitives", "native-source-visibility",
                              "native-source-visibility-chunk", "wall-equivalence-pair-batch"})


def _stage_pack(value):
    # Preserve insertion order and exact tuple/list/map key types. Native
    # string-key mappings are by far the common case in source lineage; keep
    # their JSON shape instead of allocating a list of pairs for every map.
    # Escape reserved keys and integer-key maps with an explicit tagged map.
    kind = type(value)
    if kind is dict:
        if all(type(k) is str and k not in ("$stage_tuple", "$stage_map") for k in value):
            return {k: _stage_pack(v) for k, v in value.items()}
        if any(type(k) not in (str, int) for k in value):
            raise ValueError("unsupported stage key")
        return {"$stage_map": [[k, _stage_pack(v)] for k, v in value.items()]}
    if kind is tuple:
        return {"$stage_tuple": [_stage_pack(v) for v in value]}
    if kind is list:
        return [_stage_pack(v) for v in value]
    if value is None or kind in (str, bool, int, float):
        return value
    raise ValueError("unsupported stage value")


def _stage_object_hook(value):
    # JSON's decoder already reconstructs nested arrays/objects bottom-up.
    # There is no second recursive walk over millions of primitive values.
    if "$stage_tuple" in value:
        if set(value) != {"$stage_tuple"} or type(value["$stage_tuple"]) is not list:
            raise ValueError("invalid stage tuple")
        return tuple(value["$stage_tuple"])
    if "$stage_map" in value:
        if set(value) != {"$stage_map"} or type(value["$stage_map"]) is not list:
            raise ValueError("invalid stage map")
        result = {}
        for pair in value["$stage_map"]:
            if type(pair) is not list or len(pair) != 2:
                raise ValueError("invalid stage map entry")
            key, item = pair
            if type(key) not in (str, int) or key in result:
                raise ValueError("invalid stage map key")
            result[key] = item
        return result
    return value


@lru_cache(maxsize=1)
def _geometry_dependency_versions():
    import importlib.metadata as metadata
    dependencies = []
    for name in ("numpy", "opencv-python", "opencv-python-headless", "shapely", "fonttools"):
        try:
            dependencies.append((name, metadata.version(name)))
        except metadata.PackageNotFoundError:
            dependencies.append((name, None))
    return tuple(dependencies)


_STAGE_JSON_ENCODER = json.JSONEncoder(allow_nan=False, separators=(",", ":"))


def cached_geometry_stage(stage, inputs, compute):
    """Reuse a pure kernel for exact typed inputs in the pinned private cache.

    No cached result may be a source seal, authority object, or commercial row.
    The local key is not a boundary against malicious equal-privilege code.
    Missing/invalid/unrepresentable entries fall back to the ordinary kernel.
    """
    if stage not in _GEOMETRY_STAGES:
        raise ValueError("unknown geometry checkpoint stage")
    root, app = os.environ.get(_ROOT), os.environ.get(_APP)
    if not root or not app:
        return compute()
    try:
        import fitz
        # Installed dependency versions are stable within the pinned worker;
        # avoid repeated distribution metadata scans for every sweep batch.
        dependencies = list(_geometry_dependency_versions())
        context = _STAGE_JSON_ENCODER.encode(
            _stage_pack(("geometry-stage-v2", app, stage, sys.version,
                         fitz.VersionBind, dependencies, os.environ.get("GPTMAX_W2_SHORT_SOURCE_AUDIT"), inputs))
        ).encode()
        if len(context) > _LIMIT:
            raise ValueError("oversized stage inputs")
        directory = _private_directory(Path(root))
        key = _read(directory / ".local-key", 32)
        if len(key) != 32:
            raise ValueError("invalid stage key")
        target = directory / (hashlib.sha256(context).hexdigest() + ".stage")
        try:
            data = _read(target, _LIMIT)
            signature, body = data[:32], data[32:]
            if hmac.compare_digest(signature, _checkpoint_mac(key, context, body)):
                return json.loads(body, object_hook=_stage_object_hook)
        except (OSError, ValueError, TypeError, RecursionError):
            pass
    except (OSError, ValueError, TypeError, RecursionError, ImportError):
        return compute()
    result = compute()
    try:
        body = _STAGE_JSON_ENCODER.encode(_stage_pack(result)).encode()
        if len(body) + 32 <= _LIMIT:
            _publish(target, _checkpoint_mac(key, context, body) + body, replace_invalid=True)
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return result


def checkpoint_geometry(stage):
    """Wrap a deterministic primitive kernel without bypassing caller gates."""
    from functools import wraps
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            return cached_geometry_stage(stage, (args, kwargs), lambda: function(*args, **kwargs))
        return wrapped
    return decorate
