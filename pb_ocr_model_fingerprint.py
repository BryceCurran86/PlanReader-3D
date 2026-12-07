"""Verify pinned local RapidOCR assets and bind them to the actual ONNX engine.

Opt-in only. No model selection or download, no measurement authority.
Unknown model implementations, missing dependencies and changed assets disable
persistent reuse; ordinary inference still follows its existing path.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import re
import stat

MANIFEST_ENV = "PB_OWNER_OCR_MODEL_MANIFEST"
MANIFEST_SHA_ENV = "PB_OWNER_OCR_MODEL_MANIFEST_SHA256"
_ROLES = frozenset({"config", "registry", "det", "cls", "rec"})
_LOG = logging.getLogger(__name__)


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _regular_path(path):
    path = Path(path).absolute()
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        ):
            raise ValueError("symbolic model asset path")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("model asset is not a regular file")
    return path


def _stamp(path):
    info = _regular_path(path).stat()
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _hash_asset(path):
    path = _regular_path(path)
    before = _stamp(path)
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if _stamp(path) != before:
        raise ValueError("model asset changed while hashing")
    return actual, before


def _manifest(path, expected):
    if not _sha(expected):
        raise ValueError("independent OCR manifest SHA-256 required")
    path = _regular_path(path)
    before = _stamp(path)
    with path.open("rb") as stream:
        payload = stream.read(65537)
    if len(payload) > 65536 or hashlib.sha256(payload).hexdigest() != expected or _stamp(path) != before:
        raise ValueError("OCR manifest digest or size mismatch")
    data = json.loads(payload)
    if type(data) is not dict or set(data) != {"rapidocr_version", "assets", "characters_sha256"}:
        raise ValueError("invalid OCR model manifest schema")
    if not isinstance(data["rapidocr_version"], str) or not _sha(data["characters_sha256"]):
        raise ValueError("invalid OCR manifest identity")
    assets = data["assets"]
    if type(assets) is not dict or set(assets) not in (_ROLES, _ROLES | {"dictionary"}):
        raise ValueError("incomplete OCR model asset roster")
    for role, item in assets.items():
        if (type(item) is not dict or set(item) != {"path", "sha256"}
                or not isinstance(item["path"], str) or not item["path"]
                or not _sha(item["sha256"])):
            raise ValueError("invalid OCR model asset record")
    return path, data


def validate_manifest_pin(path, expected):
    """Validate the independent manifest pin before workers are launched."""
    return _manifest(path, expected)[0]


def _check_embedded_onnx(path):
    """External tensor files are not covered by an ONNX file's own digest."""
    import onnx

    model = onnx.load_model(str(path), load_external_data=False)

    def visit(message):
        if message.DESCRIPTOR.full_name == "onnx.TensorProto":
            if message.external_data or message.data_location == 1:
                raise ValueError("external ONNX tensors are not supported by OCR cache")
        for field, value in message.ListFields():
            if field.type == field.TYPE_MESSAGE:
                if field.is_repeated:
                    for child in value:
                        visit(child)
                else:
                    visit(value)

    visit(model)


def _canonical(value):
    def convert(item):
        if isinstance(item, Path):
            return str(item)
        raise TypeError("unsupported runtime OCR configuration")

    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=convert).encode()


def characters_digest(characters):
    if type(characters) not in (list, tuple) or not characters or any(type(c) is not str for c in characters):
        raise ValueError("unverified OCR character vocabulary")
    return hashlib.sha256(_canonical(list(characters))).hexdigest()


@dataclass(frozen=True)
class ModelAsset:
    role: str
    path: Path
    sha256: str
    stamp: tuple


@dataclass(frozen=True)
class PreparedModel:
    manifest: Path
    manifest_sha256: str
    version: str
    characters_sha256: str
    assets: tuple[ModelAsset, ...]

    def by_role(self):
        return {asset.role: asset for asset in self.assets}

    def verify_unchanged(self, *, rehash=False):
        for asset in self.assets:
            if _stamp(asset.path) != asset.stamp:
                raise ValueError("OCR model asset changed after verification")
            if rehash and _hash_asset(asset.path) != (asset.sha256, asset.stamp):
                raise ValueError("OCR model bytes changed after verification")


def prepare_model(package, manifest_path, manifest_sha):
    path, data = _manifest(manifest_path, manifest_sha)
    version = importlib.metadata.version("rapidocr")
    if version != data["rapidocr_version"]:
        raise ValueError("RapidOCR distribution version mismatch")
    package_root = Path(package.__file__).absolute().parent
    assets = []
    for role, item in sorted(data["assets"].items()):
        file = _regular_path(path.parent / item["path"])
        actual, stamp = _hash_asset(file)
        if actual != item["sha256"]:
            raise ValueError("OCR model asset digest mismatch")
        if role in {"det", "cls", "rec"}:
            _check_embedded_onnx(file)
        assets.append(ModelAsset(role, file, actual, stamp))
    prepared = PreparedModel(path, manifest_sha, version, data["characters_sha256"], tuple(assets))
    roles = prepared.by_role()
    if (not roles["config"].path.samefile(package_root / "config.yaml")
            or not roles["registry"].path.samefile(package_root / "default_models.yaml")):
        raise ValueError("OCR configuration does not belong to loaded package")
    if len({roles[name].path for name in ("det", "cls", "rec")}) != 3:
        raise ValueError("OCR model roles must have distinct files")
    prepared.verify_unchanged()
    return prepared


def prepare_from_environment(package):
    path, digest = os.environ.get(MANIFEST_ENV), os.environ.get(MANIFEST_SHA_ENV)
    if not path or not digest:
        return None
    try:
        return prepare_model(package, path, digest)
    except Exception as exc:
        # Optional performance feature must never replace normal recognition.
        _LOG.warning("Persistent OCR disabled: model preflight failed (%s)", type(exc).__name__)
        return None


def _session(component):
    import onnxruntime

    queue = [component]
    seen = set()
    while queue and len(seen) < 16:
        value = queue.pop(0)
        if value is None or id(value) in seen:
            continue
        seen.add(id(value))
        if isinstance(value, onnxruntime.InferenceSession):
            return value
        for name in ("session", "infer", "infer_session", "ort_session"):
            child = getattr(value, name, None)
            if child is not None:
                queue.append(child)
    raise ValueError("unsupported RapidOCR ONNX session layout")


def _component(engine, role):
    for attr in (f"text_{role}", {"det": "text_detector", "cls": "text_classifier", "rec": "text_recognizer"}[role]):
        component = getattr(engine, attr, None)
        if component is not None:
            return component
    loader = getattr(engine, f"_load_{role}_model", None)
    if callable(loader):
        component = loader()
        if component is not None:
            return component
    raise ValueError("unsupported RapidOCR component layout")


def _runtime_configuration(engine):
    from omegaconf import OmegaConf

    if not OmegaConf.is_config(engine.cfg):
        raise ValueError("unverified RapidOCR runtime configuration")
    return OmegaConf.to_container(engine.cfg, resolve=True, enum_to_str=True)


@dataclass(frozen=True)
class ModelBinding:
    engine: object
    prepared: PreparedModel
    providers: tuple
    sessions: tuple

    def fingerprint(self, engine):
        if self.engine is not engine:
            return None
        if (os.environ.get(MANIFEST_ENV) != str(self.prepared.manifest)
                or os.environ.get(MANIFEST_SHA_ENV) != self.prepared.manifest_sha256):
            return None
        try:
            validate_manifest_pin(self.prepared.manifest, self.prepared.manifest_sha256)
            if not all(getattr(engine, f"use_{role}", False) is True for role in ("det", "cls", "rec")):
                return None
            self.prepared.verify_unchanged()
            roles = self.prepared.by_role()
            for role, original_session, original_providers in self.sessions:
                component = getattr(engine, f"text_{role}", None)
                if component is None:
                    component = getattr(engine, {"det": "text_detector", "cls": "text_classifier", "rec": "text_recognizer"}[role], None)
                session = _session(component)
                loaded = getattr(session, "_model_path", None)
                if (session is not original_session or not isinstance(loaded, (str, Path))
                        or not Path(loaded).samefile(roles[role].path)
                        or _canonical((session.get_providers(), session.get_provider_options())) != original_providers):
                    return None
                if role == "rec" and characters_digest(getattr(getattr(component, "postprocess_op", None), "character", None)) != self.prepared.characters_sha256:
                    return None
            payload = [
                "rapidocr-verified-assets-v1", self.prepared.version,
                self.prepared.manifest_sha256,
                [(asset.role, asset.sha256) for asset in self.prepared.assets],
                self.prepared.characters_sha256, self.providers,
                _runtime_configuration(engine),
            ]
            return hashlib.sha256(_canonical(payload)).hexdigest()
        except Exception:
            return None


def bind_loaded_engine(engine, prepared):
    if prepared is None:
        return None
    try:
        # Only support the ordinary full OCR engine. Do not initialize
        # deliberately disabled stages or silently substitute another model.
        if not all(getattr(engine, f"use_{role}", False) is True for role in ("det", "cls", "rec")):
            raise ValueError("unsupported inactive OCR model stage")
        prepared.verify_unchanged()
        roles = prepared.by_role()
        providers = []
        sessions = []
        for role in ("det", "cls", "rec"):
            component = _component(engine, role)
            session = _session(component)
            loaded = getattr(session, "_model_path", None)
            if not isinstance(loaded, (str, Path)) or not _regular_path(loaded).samefile(roles[role].path):
                raise ValueError("actual loaded OCR model is not the pinned asset")
            provider_config = (session.get_providers(), session.get_provider_options())
            providers.append((role, *provider_config))
            sessions.append((role, session, _canonical(provider_config)))
            if role == "rec":
                chars = getattr(getattr(component, "postprocess_op", None), "character", None)
                if characters_digest(chars) != prepared.characters_sha256:
                    raise ValueError("OCR character vocabulary digest mismatch")
        config = _runtime_configuration(engine)
        rec_config = config.get("Rec", {})
        dictionary = rec_config.get("rec_keys_path")
        if dictionary and ("dictionary" not in roles
                           or not _regular_path(dictionary).samefile(roles["dictionary"].path)):
            raise ValueError("unverified OCR dictionary file")
        prepared.verify_unchanged(rehash=True)
        binding = ModelBinding(engine, prepared, tuple(providers), tuple(sessions))
        if binding.fingerprint(engine) is None:
            raise ValueError("OCR runtime fingerprint unavailable")
        return binding
    except Exception as exc:
        _LOG.warning("Persistent OCR disabled: loaded model verification failed (%s)", type(exc).__name__)
        return None
