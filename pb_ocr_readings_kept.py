"""Keep what the text reader found in an image, so a sheet already read is not read again when a plan is opened a second time.

A reading is found by the image's own pixels and the reader's own version and model files: one changed pixel or a new model
is a new reading. What comes back is exactly what the reader gave. It is off until the app turns it on with ``keep_in``,
so tests and accuracy replays always read the drawing itself. The files stay on the computer the app runs on.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

MOST_BYTES = 200 * 1024**2
_FOLDER: Path | None = None


def keep_in(folder: str | Path | None) -> None:
    """Keep readings in this folder from now on, or stop keeping them with ``None``."""
    global _FOLDER
    _FOLDER = None if folder is None else Path(folder)


@lru_cache(maxsize=1)
def _reader_identity() -> str:
    import onnxruntime
    import rapidocr

    models = sorted((Path(rapidocr.__file__).parent / "models").glob("*"))
    parts = [getattr(rapidocr, "__version__", ""), onnxruntime.__version__]
    parts += [hashlib.sha256(p.read_bytes()).hexdigest() for p in models if p.is_file()]
    from importlib.metadata import PackageNotFoundError, version

    with suppress(PackageNotFoundError):  # the model files already say which reader this is
        parts.append(version("rapidocr"))
    return "|".join(parts)


def _place(image: Any, settings: str) -> Path:
    said = repr((image.shape, str(image.dtype), settings, _reader_identity())).encode()
    return _FOLDER / f"{hashlib.sha256(said + image.tobytes()).hexdigest()}.npz"


def _find(path: Path) -> Any:
    import numpy as np

    try:
        with np.load(path, allow_pickle=False) as kept:
            said = json.loads(str(kept["said"]))
            boxes = kept["boxes"] if said["found"] else None
        os.utime(path)
        return SimpleNamespace(boxes=boxes, txts=tuple(said["txts"]) if said["found"] else None,
                               scores=tuple(said["scores"]) if said["found"] else None)
    except (OSError, ValueError, KeyError, EOFError):
        return None


def _keep(path: Path, result: Any) -> None:
    import numpy as np

    boxes, txts, scores = (getattr(result, k, None) for k in ("boxes", "txts", "scores"))
    found = boxes is not None and txts is not None and scores is not None
    said = {"found": found, "txts": [str(t) for t in txts] if found else [], "scores": [float(s) for s in scores] if found else []}
    held = io.BytesIO()
    np.savez_compressed(held, boxes=np.asarray(boxes) if found else np.zeros(0), said=np.asarray(json.dumps(said)))
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, part = tempfile.mkstemp(dir=path.parent, suffix=".part")
    with os.fdopen(handle, "wb") as f:
        f.write(held.getvalue())
    os.replace(part, path)
    _make_room(path.parent)


def _make_room(folder: Path) -> None:
    """Drop the readings used longest ago once the folder is over its size."""
    files = [(p.stat().st_mtime, p.stat().st_size, p) for p in folder.glob("*.npz")]
    over = sum(size for _t, size, _p in files) - MOST_BYTES
    for _t, size, p in sorted(files, key=lambda f: f[0]):
        if over <= 0:
            return
        p.unlink(missing_ok=True)
        over -= size


def read(engine: Any, image: Any, settings: str) -> Any:
    """The engine's reading of the image: the kept one when this very image was read before."""
    if _FOLDER is None or not hasattr(image, "tobytes"):
        return engine(image)
    path = _place(image, settings)
    if (kept := _find(path)) is not None:
        return kept
    result = engine(image)
    try:
        _keep(path, result)
    except (OSError, TypeError, ValueError):
        pass  # a full or read-only disk only costs the time of reading again
    return result


class ReaderThatRemembers:
    """An ordinary single reader whose finished readings are kept."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def __call__(self, image: Any, *args: Any, **kwargs: Any) -> Any:
        return self._engine(image, *args, **kwargs) if args or kwargs else read(self._engine, image, "single")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)
