"""Keep each page's finished trace while the app is running, so measuring a plan again after a correction or a typed height traces nothing twice.

The trace of a page depends on the drawing alone: corrections and typed heights are worked in afterwards, from the trace. It is found by the original
document, the page and everything drawn and written on that page as it was traced. It is on only inside the app's own reading, so tests and accuracy
replays always trace the drawing itself. Traces are held in memory only and go when the app closes.
"""
from __future__ import annotations

import pickle
import threading
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from typing import Any, Optional

MOST_BYTES = 150 * 1024**2
_LOCK = threading.Lock()
_KEPT: "OrderedDict[str, tuple[str, bytes]]" = OrderedDict()
_ON: ContextVar[bool] = ContextVar("page_traces_are_kept", default=False)
_ORIGINAL: ContextVar[Optional[str]] = ContextVar("original_document_being_traced", default=None)


@contextmanager
def keeping_page_traces():
    before = _ON.set(True)
    try:
        yield
    finally:
        _ON.reset(before)


def forget() -> None:
    with _LOCK:
        _KEPT.clear()


@contextmanager
def tracing(original_digest: str):
    """The document the user registered, whatever upright or redrawn copy the pages are traced from."""
    before = _ORIGINAL.set(_ORIGINAL.get() or original_digest)
    try:
        yield
    finally:
        _ORIGINAL.reset(before)


def key_for(doc: Any, page_index: int, route: str) -> Optional[str]:
    if not _ON.get() or _ORIGINAL.get() is None:
        return None
    from pb_residential_scale_unprinted import scale_given
    from pb_residential_scan_redraw import read_from_a_scan
    from pb_shared_native_vector_inventory import picture_info, shared_native_drawings, shared_native_words

    page = doc[page_index]
    said = sha256(repr((_ORIGINAL.get(), page_index, len(doc), route, page.rotation, tuple(page.rect), read_from_a_scan(page_index), *([told] if (told := scale_given(page_index)) else []))).encode())
    said.update(repr(shared_native_drawings(page)).encode())
    said.update(repr(shared_native_words(page)).encode())
    said.update(repr([(i["bbox"], i.get("digest")) for i in picture_info(page)]).encode())
    return said.hexdigest()


def _renamed(value: Any, old: str, new: str) -> Any:
    """The same result, naming the copy it is used with now."""
    if value == old and isinstance(value, str):
        return new
    if isinstance(value, dict):
        return {k: _renamed(v, old, new) for k, v in value.items()}
    if type(value) in (list, tuple):
        return type(value)(_renamed(v, old, new) for v in value)
    return value


def find(key: Optional[str], digest: str) -> Any:
    if key is None:
        return None
    with _LOCK:
        kept = _KEPT.get(key)
        if kept is None:
            return None
        _KEPT.move_to_end(key)
    old, held = kept
    value = pickle.loads(held)          # written by this very process, never read from a file
    return value if old == digest else _renamed(value, old, digest)


def keep(key: Optional[str], digest: str, value: Any) -> None:
    if key is None:
        return
    try:
        held = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    except (pickle.PicklingError, TypeError, AttributeError):
        return                          # only costs the time of tracing again
    if len(held) > MOST_BYTES // 3:
        return
    with _LOCK:
        _KEPT[key] = (digest, held)
        while sum(len(h) for _d, h in _KEPT.values()) > MOST_BYTES:
            _KEPT.popitem(last=False)


__all__ = ["keeping_page_traces", "forget", "tracing", "key_for", "find", "keep"]
